import assert from "node:assert/strict";
import type { AvatarBackend, PulseResult, ResolvedCue, ResetReason } from "../src/avatar/backend";
import type { Rating, StageDirection } from "../src/avatar/contract";
import { AvatarDirector } from "../src/avatar/director";
import { cueRating, ratingOf } from "../src/avatar/ratings";
import { createMicroLife, REST_POSE } from "../src/avatar/microLife";
import { makeTouchCue } from "../src/avatar/touchCues";

function rig(supports: (cue: ResolvedCue) => boolean, maxRating: Rating = "adult") {
  let now = 0;
  let reply: PulseResult = "started";
  const pulses: { cues: readonly ResolvedCue[]; rating: Rating }[] = [];
  const resets: [number, ResetReason][] = [];
  const caps = { parameterIds: [], maxRating, supports };
  const backend: AvatarBackend = {
    async init() {},
    destroy() {},
    capabilities: () => caps,
    apply() {},
    playReaction(cues, rating) { pulses.push({ cues, rating }); return reply; },
    reset(epoch, reason) { resets.push([epoch, reason]); },
    isContextLost: () => false,
  };
  const director = new AvatarDirector(backend, () => now);
  return {
    director, pulses, resets,
    responses(value: PulseResult) { reply = value; },
    at(time: number) { now = time; return director.frame(0.016).channels; },
  };
}

{
  const { director, at, resets } = rig(() => true);
  director.setScene(1);
  let changes = 0;
  const unsubscribe = director.subscribe(() => { changes++; });
  const chat = director.openSource("chat", 1);
  const touch = director.openSource("touch", 1);
  const heartbeat = director.openSource("heartbeat", 1);
  const wrongChat = director.openSource("chat", 2);
  const thinking = { group: "activity", id: "thinking" } as const;
  assert.equal(chat.replace(1, [thinking], 120), "accepted");
  assert.equal(chat.replace(1, []), "stale");
  assert.equal(chat.replace(0, []), "stale");
  assert.equal(wrongChat.replace(1, [thinking]), "stale");
  assert.equal(heartbeat.pulse(0, { group: "reaction", id: "greeting" }), "invalid");
  assert.equal(heartbeat.replace(1, []), "invalid", "background replacements require TTL");
  assert.equal(heartbeat.replace(1, [{ group: "activity", id: "sleepy" },
    { group: "physiology", signals: { blush: 0.9 } }], 100), "accepted");
  assert.equal(touch.replace(1, [{ group: "gaze", target: "touched spot" },
    { group: "activity", id: "listening" }, { group: "physiology", signals: { blush: 0.3 } }], 5), "accepted");
  assert.equal(at(1).activity?.id, "listening");
  assert.equal(at(1).gaze?.target, "touched spot");
  assert.equal(at(1).physiology?.signals.blush, 0.9, "numeric signals combine by max");
  const previousChanges = changes;
  assert.equal(at(5).activity?.id, "thinking");
  assert.equal(at(5).gaze, undefined);
  assert.equal(changes, previousChanges + 1);
  assert.equal(touch.replace(2, [{ group: "activity", id: "relaxed" }]), "accepted");
  touch.close();
  assert.equal(touch.replace(3, []), "stale");
  assert.equal(at(20).activity?.id, "thinking");
  chat.close();
  assert.equal(at(20).activity?.id, "sleepy");
  assert.equal(at(100).activity, undefined);
  director.setScene(2);
  director.setScene(1);
  assert.equal(heartbeat.replace(2, [thinking], 100), "stale", "returning to a scene does not revive old sources");
  assert.deepEqual(resets, [[1, "scene"], [2, "scene"], [3, "scene"]]);
  unsubscribe();
}

{
  const lookedAt: ResolvedCue[] = [];
  const { director, at, resets, pulses, responses } = rig((cue) => {
    lookedAt.push(cue);
    return cue.group !== "gesture" && !(cue.group === "emotion" && cue.id.startsWith("x:"));
  });
  const source = director.openSource("chat", null);
  assert.equal(source.pulse(1, { group: "gesture", id: "deep kiss" }), "started");
  assert.deepEqual(lookedAt.map((cue) => cue.group), ["gesture", "posture", "emotion"]);
  assert.deepEqual(pulses[0], { cues: [{ group: "posture", id: "lean in" }, { group: "emotion", id: "affectionate" }],
    rating: "general" });
  assert.equal(ratingOf("emotion", "x:demo:mystery"), "adult");
  assert.equal(ratingOf("gesture", "deep kiss"), "adult");
  assert.equal(ratingOf("gesture", "blow kiss"), "romantic");
  assert.equal(ratingOf("touchZone", "bra strap"), "adult");
  assert.equal(ratingOf("touchZone", "thigh"), "romantic");
  assert.equal(ratingOf("touchZone", "lower thigh"), "romantic");
  const missingRating = { group: "stageDirection", text: "lower her eyes" } as StageDirection;
  const before = lookedAt.length;
  assert.equal(source.pulse(2, missingRating), "blocked");
  assert.equal(source.pulse(3, { group: "emotion", id: "x:demo:mystery", valence: 0.4 }), "blocked");
  assert.equal(lookedAt.length, before, "the gate runs before capabilities");

  director.setPreferences({ adult: true, liveliness: "subtle" });
  assert.equal(source.pulse(4, missingRating), "started");
  assert.deepEqual(pulses.at(-1), { cues: [{ ...missingRating, rating: "adult" }], rating: "adult" });
  assert.equal(source.replace(5, [{ group: "emotion", id: "x:demo:mystery", valence: 0.4 }]), "accepted");
  assert.equal(at(1).emotionDimensions?.dimensions.valence, 0.4);
  assert.equal(source.replace(6, [{ group: "emotion", id: "x:demo:mystery" }]), "accepted");
  assert.equal(at(2).emotionDimensions, undefined);
  assert.equal(source.replace(7, [{ group: "emotion", id: "aroused" },
    { group: "physiology", signals: { "arousal flush": 0.9, "breath depth": 0.2 } }]), "accepted");
  assert.equal(at(3).emotion?.id, "aroused");
  director.setPreferences({ adult: false, liveliness: "subtle" });
  assert.deepEqual(resets, [[0, "adult-revoked"]]);
  assert.equal(at(4).emotion?.id, "flustered");
  assert.equal(at(4).physiology?.signals["arousal flush"], undefined);
  assert.equal(at(4).physiology?.signals["breath depth"], 0.2);
  director.setPreferences({ adult: true, liveliness: "subtle" });
  assert.equal(at(5).emotion?.id, "flustered", "revoked adult holds do not resume");

  responses("busy");
  const count = pulses.length;
  assert.equal(source.pulse(8, { group: "reaction", id: "poke" }), "busy");
  assert.equal(source.pulse(8, { group: "reaction", id: "poke" }), "stale");
  responses("started");
  at(6);
  assert.equal(pulses.length, count + 1, "a busy pulse is never retried");
  responses("not-ready");
  const touch = makeTouchCue("left_shoulder", "quick", "PokeReaction");
  assert.equal(source.pulse(9, touch), "not-ready");
  assert.deepEqual(pulses.at(-1)?.cues, [touch]);
  assert.equal(source.pulse(10, makeTouchCue("menu:lips_kiss", "hold_release", "PatReaction")), "not-ready");
  director.setPreferences({ adult: false, liveliness: "off" });
  assert.equal(source.pulse(11, makeTouchCue("menu:lips_kiss", "quick", "TapReaction")), "blocked");
}

{
  const { director, pulses } = rig(() => true);
  const source = director.openSource("greeting", null);
  const legacy = { group: "reaction", id: "legacy motion" } as const;
  assert.equal(cueRating({ ...legacy, motionGroup: "TapReaction" }), "general");
  assert.equal(source.pulse(0, { ...legacy, motionGroup: "UnknownClip" }), "blocked");
  assert.equal(source.pulse(1, makeTouchCue("head", "quick", "UnknownClip")), "blocked");
  assert.equal(pulses.length, 0);
  assert.equal(source.pulse(2, { ...legacy, motionGroup: "TapReaction" }), "started");
  director.setPreferences({ adult: true, liveliness: "subtle" });
  assert.equal(source.pulse(3, { ...legacy, motionGroup: "UnknownClip" }), "started");
  assert.equal(pulses.at(-1)?.rating, "adult");
}

{
  const { director, at } = rig((cue) => cue.group === "emotion" || cue.group === "gaze", "general");
  director.setPreferences({ adult: true, liveliness: "lively" });
  const source = director.openSource("diary", null);
  assert.equal(source.replace(0, [{ group: "emotion", id: "tsundere denial" }], 100), "accepted");
  // A body that supports this cue receives it directly.
  assert.equal(at(5).emotion?.id, "tsundere denial");
  assert.equal(source.replace(1, [{ group: "emotion", id: "smitten" }], 100), "accepted");
  assert.equal(at(10).emotion?.id, "affectionate", "a restricted backend still gets the general fallback");
}

{
  let now = 0;
  const clock = () => now;
  const subtle = createMicroLife(415, clock);
  const lively = createMicroLife(415, clock);
  const replay = createMicroLife(415, clock);
  const timeline = Array.from({ length: 1_000 }, (_, i) => {
    now = i * 20;
    const soft = subtle.sample("subtle");
    const active = lively.sample("lively");
    assert.deepEqual(active, replay.sample("lively"));
    assert.ok(Math.abs(soft.gazeX) <= Math.abs(active.gazeX));
    assert.ok(Math.abs(soft.breath - 0.5) <= Math.abs(active.breath - 0.5) + 1e-12);
    return active;
  });
  assert.ok(timeline.some((pose) => pose.closing));
  assert.ok(timeline.some((pose) => pose.gazeX !== 0));
  assert.deepEqual(lively.sample("off"), REST_POSE);
  const held = lively.sample("lively", { gaze: true, eyelids: true });
  assert.deepEqual([held.eyeOpen, held.gazeX, held.gazeY], [1, 0, 0]);
}

console.log("PASS: avatar source ownership, TTL, scene epochs, ratings, pulse results and deterministic micro-life");
