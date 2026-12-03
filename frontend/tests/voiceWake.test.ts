import assert from "node:assert/strict";
import { SpeechPlayer, type PendingSpeech } from "../src/audio/SpeechPlayer";
import { runReplayVoice } from "../src/audio/replayVoice";
import {
  MAX_EVENTS_PER_REPLY,
  detectDeviceKind,
  reportVoiceDiag,
  resetVoiceDiagStateForTest,
  setVoiceDiagSinkForTest,
  type VoiceDiagEvent,
} from "../src/audio/voiceDiagnostics";

const RATE = 32000;
function wavHeader(): Uint8Array {
  const b = new Uint8Array(44);
  const v = new DataView(b.buffer);
  const put = (at: number, s: string) => {
    for (let i = 0; i < 4; i++) b[at + i] = s.charCodeAt(i);
  };
  put(0, "RIFF"); v.setUint32(4, 0xffffffff, true); put(8, "WAVE");
  put(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  put(36, "data"); v.setUint32(40, 0xffffffff, true);
  return b;
}
const pcm = (seconds: number) => new Uint8Array(Math.round(seconds * RATE) * 2);

class FakeSource {
  buffer: { duration: number } | null = null;
  onended: (() => void) | null = null;
  at = 0;
  stopped = false;
  connect() {}
  disconnect() {}
  start(at: number) {
    this.at = at;
    FakeAudioContext.last.started.push(this);
  }
  stop() { this.stopped = true; }
}

type ResumeMode = "ok" | "hang" | "stay-suspended";

class FakeAudioContext {
  static count = 0;
  static last: FakeAudioContext;
  static initialState = "suspended";
  static resumeMode: ResumeMode = "ok";

  state: string;
  currentTime = 0;
  destination = {};
  started: FakeSource[] = [];
  resumeCalls = 0;
  private listeners = new Set<() => void>();

  constructor() {
    FakeAudioContext.count += 1;
    FakeAudioContext.last = this;
    this.state = FakeAudioContext.initialState;
  }

  addEventListener(type: string, fn: () => void) {
    if (type === "statechange") this.listeners.add(fn);
  }

  removeEventListener(type: string, fn: () => void) {
    if (type === "statechange") this.listeners.delete(fn);
  }

  setState(next: string) {
    this.state = next;
    for (const fn of [...this.listeners]) fn();
  }

  createAnalyser() {
    return {
      fftSize: 256,
      smoothingTimeConstant: 0,
      connect() {},
      disconnect() {},
      getByteTimeDomainData(samples: Uint8Array) { samples.fill(140); },
    };
  }

  createBuffer(channels: number, frames: number, sampleRate: number) {
    const data = Array.from({ length: channels }, () => new Float32Array(frames));
    return { duration: frames / sampleRate, getChannelData: (c: number) => data[c] };
  }

  createBufferSource() { return new FakeSource(); }

  resume(): Promise<void> {
    this.resumeCalls += 1;
    if (FakeAudioContext.resumeMode === "hang") {
      return new Promise<void>(() => undefined);
    }
    if (FakeAudioContext.resumeMode === "stay-suspended") {
      return Promise.resolve();
    }
    this.setState("running");
    return Promise.resolve();
  }

  suspendCalls = 0;
  suspend(): Promise<void> {
    this.suspendCalls += 1;
    this.setState("suspended");
    return Promise.resolve();
  }

  close(): Promise<void> {
    this.setState("closed");
    return Promise.resolve();
  }

  pass(seconds: number) {
    this.currentTime += seconds;
    for (const s of [...this.started]) {
      if (!s.stopped && s.buffer && s.at + s.buffer.duration <= this.currentTime + 1e-9) {
        this.started.splice(this.started.indexOf(s), 1);
        s.onended?.();
      }
    }
  }
}

const globals = globalThis as any;
const original = {
  AudioContext: globals.AudioContext,
  fetch: globals.fetch,
  raf: globals.requestAnimationFrame,
  caf: globals.cancelAnimationFrame,
};

const diagEvents: VoiceDiagEvent[] = [];
const fetchedUrls: string[] = [];
let feed: ReadableStreamDefaultController<Uint8Array> | null = null;
const tick = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

globals.AudioContext = FakeAudioContext;
globals.requestAnimationFrame = () => 1;
globals.cancelAnimationFrame = () => undefined;
globals.fetch = async (url: string) => {
  fetchedUrls.push(String(url));
  const body = new ReadableStream<Uint8Array>({ start(c) { feed = c; } });
  return new Response(body, { status: 200, headers: { "X-Amadeus-Voice-Chars": "10" } });
};

setVoiceDiagSinkForTest((ev) => { diagEvents.push(ev); });

try {
  // -- 1. Interrupted state triggers resume(), single AudioContext reused ---
  resetVoiceDiagStateForTest();
  diagEvents.length = 0;
  fetchedUrls.length = 0;
  FakeAudioContext.count = 0;
  FakeAudioContext.initialState = "interrupted";
  FakeAudioContext.resumeMode = "ok";

  const pendingHistory: (PendingSpeech | null)[] = [];
  const player = new SpeechPlayer({
    onSpeakingChange() {},
    onAmplitude() {},
    onPendingChange: (p) => pendingHistory.push(p),
    resumeTimeoutMs: 40,
  });
  player.setPlayback("instant");

  const p1 = player.play("http://speech/interrupted-ok", { replyId: 101, source: "reply" });
  await tick(); await tick();
  assert.equal(FakeAudioContext.count, 1, "creates one AudioContext");
  assert.equal(FakeAudioContext.last.resumeCalls, 1, "resumes from 'interrupted' state");
  assert.equal(fetchedUrls.length, 1);
  feed!.enqueue(wavHeader());
  feed!.enqueue(pcm(0.5));
  feed!.close();
  assert.equal(await p1, "started");
  FakeAudioContext.last.pass(1);
  await tick();
  assert.ok(diagEvents.some((e) => e.event === "line_arrived" && e.reply_id === 101 && e.state_before === "interrupted" && e.state_after === "running" && e.woke === true));
  assert.ok(diagEvents.some((e) => e.event === "sound_started" && e.reply_id === 101));
  assert.ok(diagEvents.some((e) => e.event === "line_finished" && e.reply_id === 101 && (e.played_s ?? 0) >= 0.49));

  // -- 2. Stuck in "suspended": never blocks forever, no dead-clock fetch, Tap to hear her shown ---
  diagEvents.length = 0;
  fetchedUrls.length = 0;
  pendingHistory.length = 0;
  FakeAudioContext.last.setState("suspended");
  FakeAudioContext.resumeMode = "hang";

  const blocked = await player.play("http://speech/stuck-line", { replyId: 202, source: "reply" });
  assert.equal(blocked, "blocked", "returns blocked after time-boxed resume");
  assert.equal(FakeAudioContext.count, 1, "still reuses the single AudioContext");
  assert.equal(fetchedUrls.length, 0, "does NOT fetch/consume stream into a dead clock");
  assert.equal(player.hasPending(), true);
  assert.deepEqual(pendingHistory[pendingHistory.length - 1], {
    url: "http://speech/stuck-line",
    replyId: 202,
    source: "reply",
  });
  assert.ok(diagEvents.some((e) => e.event === "wake_failed" && e.reply_id === 202 && e.state === "suspended"));
  assert.ok(diagEvents.some((e) => e.event === "tap_to_hear_shown" && e.reply_id === 202));

  // Tapping "Tap to hear her" while a fresh gesture unlocks audio plays from the start:
  FakeAudioContext.resumeMode = "ok";
  const tappedPromise = player.playPending();
  await tick(); await tick();
  assert.equal(player.hasPending(), false, "pending cleared once playback starts");
  assert.equal(fetchedUrls.length, 1, "fetches held line on tap");
  feed!.enqueue(wavHeader());
  feed!.enqueue(pcm(0.5));
  feed!.close();
  assert.equal(await tappedPromise, "started");
  assert.ok(diagEvents.some((e) => e.event === "tap_to_hear_tapped" && e.reply_id === 202 && e.outcome === "played"));
  player.stop("new_message");
  assert.ok(diagEvents.some((e) => e.event === "stopped_early" && e.reply_id === 202 && e.reason === "new_message"));

  // -- 3. A new line / stop clears pending "Tap to hear her" ----------------
  FakeAudioContext.last.setState("suspended");
  FakeAudioContext.resumeMode = "stay-suspended";
  assert.equal(await player.play("http://speech/held-2", { replyId: 303, source: "reply" }), "blocked");
  assert.equal(player.hasPending(), true);
  player.stop("replay");
  assert.equal(player.hasPending(), false, "stop clears pending Tap to hear her");

  // -- 4. Wake on gesture / visibility resumes paused context ---------------
  FakeAudioContext.last.setState("suspended");
  FakeAudioContext.resumeMode = "ok";
  player.wake("visibility");
  await tick();
  assert.equal(player.contextState(), "running", "wake('visibility') resumes paused context");

  // -- 5. Replay always reacts (even with AudioContext stuck in "suspended") -
  diagEvents.length = 0;
  const statuses: string[] = [];
  const noId = await runReplayVoice({}, {
    player: {
      stopSpeech: (r) => player.stop(r),
      prepareSpeech: () => player.prepare(),
      playSpeech: (u, m) => player.play(u, m),
      contextState: () => player.contextState(),
    },
    speak: async () => ({ audioUrl: "/message_audio/generated/voice_1.wav" }),
    apiBase: "http://127.0.0.1:5050",
    setStatus: (s) => statuses.push(s),
    onAudioUrl() {},
    onRememberVoiceLine() {},
    isCurrent: () => true,
  });
  assert.equal(noId, "no_id");
  assert.ok(statuses.some((s) => s.includes("ready to replay")), "missing id still shows status");

  // Stuck AudioContext during Replay tap:
  statuses.length = 0;
  FakeAudioContext.last.setState("suspended");
  FakeAudioContext.resumeMode = "hang";
  let speakCalls = 0;
  const blockedReplay = await runReplayVoice({ id: 404 }, {
    player: {
      stopSpeech: (r) => player.stop(r),
      prepareSpeech: () => player.prepare(),
      playSpeech: (u, m) => player.play(u, m),
      contextState: () => player.contextState(),
    },
    speak: async () => { speakCalls += 1; return { speechUrl: "http://speech/404" }; },
    apiBase: "http://127.0.0.1:5050",
    setStatus: (s) => statuses.push(s),
    onAudioUrl() {},
    onRememberVoiceLine() {},
    isCurrent: () => true,
  });
  assert.equal(blockedReplay, "audio_blocked");
  assert.equal(speakCalls, 0, "does not call /speak when audio stays blocked");
  assert.equal(statuses[0], "Loading her voice...", "immediate reaction on tap");
  assert.ok(statuses[statuses.length - 1].includes("Audio could not start"), "explains why Replay could not play");
  assert.ok(diagEvents.some((e) => e.event === "replay_tapped" && e.reply_id === 404 && e.outcome === "audio_blocked"));

  // Replay with silent line still reacts visibly:
  statuses.length = 0;
  FakeAudioContext.resumeMode = "ok";
  const silentReplay = await runReplayVoice({ id: 405 }, {
    player: {
      stopSpeech: (r) => player.stop(r),
      prepareSpeech: () => player.prepare(),
      playSpeech: (u, m) => player.play(u, m),
      contextState: () => player.contextState(),
    },
    speak: async () => ({}),
    apiBase: "http://127.0.0.1:5050",
    setStatus: (s) => statuses.push(s),
    onAudioUrl() {},
    onRememberVoiceLine() {},
    isCurrent: () => true,
  });
  assert.equal(silentReplay, "silent");
  assert.equal(statuses[statuses.length - 1], "This line has no spoken audio.");

  // Replay with saved clip stops pending & plays:
  statuses.length = 0;
  fetchedUrls.length = 0;
  const savedReplayPromise = runReplayVoice({ id: 406 }, {
    player: {
      stopSpeech: (r) => player.stop(r),
      prepareSpeech: () => player.prepare(),
      playSpeech: (u, m) => player.play(u, m),
      contextState: () => player.contextState(),
    },
    speak: async () => ({ audioUrl: "/message_audio/generated/voice_406.wav" }),
    apiBase: "http://127.0.0.1:5050",
    setStatus: (s) => statuses.push(s),
    onAudioUrl() {},
    onRememberVoiceLine() {},
    isCurrent: () => true,
  });
  await tick(); await tick(); await tick();
  feed!.enqueue(wavHeader());
  feed!.enqueue(pcm(0.5));
  feed!.close();
  assert.equal(await savedReplayPromise, "playing_saved");
  assert.equal(statuses[statuses.length - 1], "Online");
  assert.ok(fetchedUrls.includes("http://127.0.0.1:5050/message_audio/generated/voice_406.wav"));

  // -- 5b. Stall watchdog: "running" but the clock never moves ---------------
  player.stop("other");
  diagEvents.length = 0;
  pendingHistory.length = 0;
  FakeAudioContext.last.setState("running");
  FakeAudioContext.resumeMode = "ok";
  const frozen = player.play("http://speech/frozen", { replyId: 505, source: "reply" });
  await tick(); await tick();
  feed!.enqueue(wavHeader());
  feed!.enqueue(pcm(0.5));
  feed!.close();
  assert.equal(await frozen, "started");
  const frozenLine = (player as any).line;
  (player as any).checkStall(frozenLine);
  assert.equal(player.hasPending(), false, "no stall before the timeout");
  frozenLine.scheduledAtMs = performance.now() - 2000; // 2 s passed, clock still at 0
  (player as any).checkStall(frozenLine);
  assert.equal(player.isBusy(), false, "frozen line is stopped");
  assert.deepEqual(player.getPending(), { url: "http://speech/frozen", replyId: 505, source: "reply", stalled: true });
  assert.ok(diagEvents.some((e) => e.event === "stopped_early" && e.reply_id === 505 && e.reason === "stall"));
  assert.ok(diagEvents.some((e) => e.event === "tap_to_hear_shown" && e.reply_id === 505 && e.reason === "stall"));
  const suspendsBefore = FakeAudioContext.last.suspendCalls;
  player.wake("gesture");
  await tick(); await tick(); await tick();
  assert.equal(FakeAudioContext.last.suspendCalls, suspendsBefore + 1, "next gesture kicks the frozen clock");
  assert.equal(player.contextState(), "running", "clock resumed after the kick");
  player.stop("replay");

  // A clock that moves is never treated as a stall:
  const moving = player.play("http://speech/moving", { replyId: 506, source: "reply" });
  await tick(); await tick();
  feed!.enqueue(wavHeader());
  feed!.enqueue(pcm(5));
  assert.equal(await moving, "started");
  const movingLine = (player as any).line;
  movingLine.scheduledAtMs = performance.now() - 2000;
  movingLine.scheduledClock = FakeAudioContext.last.currentTime - 1.9;
  (player as any).checkStall(movingLine);
  assert.equal(player.isBusy(), true, "moving clock keeps playing");
  assert.equal(player.hasPending(), false);
  player.stop("other");

  // -- 6. Device classification & per-reply diagnostic cap ------------------
  assert.equal(detectDeviceKind("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Mobile Safari/537.36"), "phone");
  assert.equal(detectDeviceKind("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)"), "tablet");
  assert.equal(detectDeviceKind("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0"), "pc");
  assert.equal(detectDeviceKind(""), "unknown");

  resetVoiceDiagStateForTest();
  diagEvents.length = 0;
  for (let i = 0; i < MAX_EVENTS_PER_REPLY + 5; i++) {
    reportVoiceDiag({ event: "context_state", reply_id: 999, state: "running" });
  }
  assert.equal(diagEvents.length, MAX_EVENTS_PER_REPLY, "caps diagnostic events per reply");

  player.destroy();
  console.log("PASS: voice wake (interrupted/suspended/time-box), Tap to hear her fallback, Replay always reacts, diagnostics & per-reply cap, stall watchdog");
} finally {
  setVoiceDiagSinkForTest(null);
  resetVoiceDiagStateForTest();
  globals.AudioContext = original.AudioContext;
  globals.fetch = original.fetch;
  globals.requestAnimationFrame = original.raf;
  globals.cancelAnimationFrame = original.caf;
}
