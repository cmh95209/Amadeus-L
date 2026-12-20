import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { CubismFramework } from "@framework/live2dcubismframework";
import { CubismModelSettingJson } from "@framework/cubismmodelsettingjson";
import { CubismMoc } from "@framework/model/cubismmoc";
import { KurisuMesh } from "../src/live2d/KurisuMesh";
import { MotionPlayer } from "../src/live2d/MotionPlayer";
import { findRealParameterIndex, KurisuModel, realParameterIds } from "../src/live2d/KurisuModel";
import { Live2DBackend, Live2DOverlay, live2dCapabilities } from "../src/live2d/Live2DBackend";
import type { ResolvedState } from "../src/avatar/backend";
import { AvatarDirector } from "../src/avatar/director";
import { REST_POSE } from "../src/avatar/microLife";
import { cueRating } from "../src/avatar/ratings";
import { generalTouchSpot, makeTouchCue } from "../src/avatar/touchCues";
import { HOLD_MOTION, interactions, type InteractionName } from "../src/interactions";
import { menuItemForSpot, TOUCH_MENU_TUNABLES, type MenuItemId, type MenuSpot, type TouchMenuMetadata } from "../src/touchMenu";

const base = new URL("../public/live2d/kurisu/", import.meta.url);
const arrayBuffer = (buffer: Uint8Array) => buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength) as ArrayBuffer;
const json = JSON.parse(await readFile(new URL("kurisu.model3.json", base), "utf8"));
// A new group must work without adding methods or fields to the player.
json.FileReferences.Motions.Wave = json.FileReferences.Motions.TapReaction;
const expectedMotionRequests = Object.values(json.FileReferences.Motions).reduce(
  (count: number, variants: any) => count + variants.length,
  0
);
const settingsBytes = new TextEncoder().encode(JSON.stringify(json));
const originalFetch = globalThis.fetch;
let requests = 0;
globalThis.fetch = async (input, init) => {
  init?.signal?.throwIfAborted();
  requests++;
  const file = new URL(String(input)).pathname.split("/").pop()!;
  return new Response(await readFile(new URL(file, base)));
};

CubismFramework.startUp();
CubismFramework.initialize();
const settings = new CubismModelSettingJson(arrayBuffer(settingsBytes), settingsBytes.byteLength);
const moc = CubismMoc.create(arrayBuffer(await readFile(new URL("kurisu.moc3", base))));
assert.ok(moc);
const model = moc.createModel();
assert.ok(model);
model.saveParameters();
const player = new MotionPlayer();
const frame = () => {
  model.loadParameters();
  player.update(model, 1 / 60);
  model.update();
};
const advance = (seconds: number) => {
  for (let i = 0; i < seconds * 60; i++) frame();
};

try {
  assert.equal(player.playMotion("TapReaction"), "not-ready");
  await player.load(settings, "http://assets/", new AbortController().signal);
  assert.equal(requests, expectedMotionRequests, "all groups are discovered and preloaded");
  assert.equal(player.playMotion("Unknown"), "missing");
  advance(1);
  const angle = CubismFramework.getIdManager().getId("Param4");
  assert.notEqual(model.getParameterValueById(angle), 0, "idle updates the actual model");
  assert.equal(player.playMotion("TapReaction"), "started");
  assert.equal(player.playMotion("TapReaction"), "busy");
  // Longer than her tap motion (KurisuSpecialTouch, 5.5 s; the old 4 s
  // assumed a shorter file and failed since 2026-10).
  advance(6);
  const mouth = CubismFramework.getIdManager().getId("ParamMouthOpenY");
  const mouthIndex = model.getParameterIndex(mouth);
  assert.equal(model.getParameterValueById(mouth), model.getParameterDefaultValue(mouthIndex), "reaction-only parameters return to base pose");
  assert.equal(player.playMotion("TapReaction"), "started", "reaction can replay after idle resumes");
  advance(6);
  assert.equal(player.playMotion("Wave"), "started", "new groups need no player changes");
  advance(4);
  assert.equal(requests, expectedMotionRequests, "clicks never fetch motion files");
  const internal = player as any;
  player.setSpeaking(true);
  advance(7);
  assert.equal(internal.manager.isFinished(), false, "talk continues beyond one cycle");
  assert.equal(player.playMotion("PatReaction"), "started");
  assert.equal(player.playMotion("TapReaction"), "busy", "reactions cannot interrupt each other");
  player.setSpeaking(false);
  assert.equal(internal.manager.getCurrentPriority(), 2, "ending speech preserves active reaction");
  advance(20);
  assert.equal(internal.manager.getCurrentPriority(), 1, "reaction returns to baseline");
  player.setSpeaking(true);
  assert.equal(player.playMotion("PatReaction"), "started");
  advance(20);
  assert.equal(internal.speaking, true);
  assert.equal(internal.manager.getCurrentPriority(), 1, "reaction returns to talk while speaking");
  player.setSpeaking(false);
  // Use the same post-save overlay as the renderer, on the actual rig.
  const overlay = new Live2DOverlay();
  const overlayState: ResolvedState = {
    epoch: 0,
    preferences: { adult: false, liveliness: "off" },
    channels: { activity: { group: "activity", id: "thinking" } },
    micro: { ...REST_POSE, eyeOpen: 0.2, closing: true, gazeX: 0.24, gazeY: 0.3, breath: 0.85 },
  };
  const fake = CubismFramework.getIdManager().getId("ParamDoesNotExist");
  assert.ok(model.getParameterIndex(fake) >= model.getParameterCount(), "SDK allocates synthetic indices");
  assert.equal(findRealParameterIndex(model, fake), -1);
  const ids = live2dCapabilities(realParameterIds(model)).parameterIds;
  const value = (name: string) => model.getParameterValueById(CubismFramework.getIdManager().getId(name));
  const pose = () => ids.map(value);
  assert.equal(ids.length, 16);
  assert.ok(ids.every((id) => findRealParameterIndex(model, CubismFramework.getIdManager().getId(id)) >= 0));
  assert.ok(!ids.includes("ParamDoesNotExist"));

  model.loadParameters();
  player.update(model, 1 / 60);
  model.saveParameters();
  const baked = pose();
  overlay.apply(model, 1, 0.35, overlayState);
  assert.deepEqual(pose(), baked, "Off preserves baked Idle/Talk parameters");
  overlay.apply(model, 1, 0.35, {
    ...overlayState, channels: { activity: { group: "activity", id: "looking at your picture" } },
  });
  assert.notDeepEqual(pose(), baked, "Off still applies the picture pose");
  model.loadParameters();
  assert.deepEqual(pose(), baked, "the picture pose never changes the saved motion pose");

  overlay.reset();
  const procedural: ResolvedState = { ...overlayState, preferences: { adult: false, liveliness: "subtle" },
    channels: { ...overlayState.channels, emotionDimensions: {
      group: "emotionDimensions", dimensions: { valence: 1, energy: 0.5, confidence: 0.5 },
    } } };
  overlay.apply(model, 2, 0.35, procedural);
  assert.deepEqual(pose(), baked, "reaction clips keep their baked parameters");
  const bakedGaze = value("ParamEyeBallX");
  overlay.apply(model, 1, 1 / 60, procedural);
  const firstGaze = value("ParamEyeBallX");
  model.loadParameters();
  overlay.apply(model, 1, 0.35, procedural);
  const fullGaze = value("ParamEyeBallX");
  const fullDelta = Math.abs(fullGaze - bakedGaze);
  const assertBlended = (gaze: number) => {
    const delta = Math.abs(gaze - bakedGaze);
    assert.ok(delta > 0 && delta < fullDelta);
  };
  assertBlended(firstGaze);
  assert.notDeepEqual(pose(), baked);
  assert.equal(value("Param6"), baked[ids.indexOf("Param6")], "thinking does not move the arms");
  const eyeSmile = value("ParamEyeRSmile");
  model.loadParameters();
  overlay.apply(model, 1, 0.02, { ...procedural, micro: { ...procedural.micro, eyeOpen: 0.25, closing: false } });
  assert.ok(eyeSmile > value("ParamEyeRSmile"), "eye smile is only used while the eyes are closing");

  model.loadParameters();
  overlay.apply(model, 2, 1 / 60, procedural);
  assertBlended(value("ParamEyeBallX"));
  model.loadParameters();
  overlay.apply(model, 2, 0.25, procedural);
  assert.deepEqual(pose(), baked, "the reaction owns the full pose after the overlay fades");
  model.loadParameters();
  overlay.apply(model, 1, 0.25, procedural);
  const switchedOff = { ...procedural, preferences: overlayState.preferences, micro: REST_POSE };
  model.loadParameters();
  overlay.apply(model, 1, 1 / 60, switchedOff);
  assertBlended(value("ParamEyeBallX"));
  model.loadParameters();
  overlay.apply(model, 1, 0.25, switchedOff);
  assert.deepEqual(pose(), baked, "Off returns fully to the baked pose after the fade");

  const heavyLids: ResolvedState = { ...procedural, channels: {
    gaze: { group: "gaze", eyeStyle: "heavy-lidded" },
    physiology: { group: "physiology", signals: { "eyelid heaviness": 0.5 } },
  }, micro: REST_POSE };
  overlay.apply(model, 1, 0.25, heavyLids);
  const unblinked = value("ParamEyeROpen");
  model.loadParameters();
  overlay.apply(model, 1, 1 / 60, { ...heavyLids, micro: { ...REST_POSE, eyeOpen: 0.1, closing: true } });
  assert.ok(value("ParamEyeROpen") < unblinked, "held eyelid style and heaviness still allow blinking");
  const closedSmile: ResolvedState = { ...procedural, channels: { gaze: { group: "gaze", eyeStyle: "closed smile" } },
    micro: REST_POSE };
  model.loadParameters();
  overlay.apply(model, 1, 1 / 60, closedSmile);
  const heldSmile = value("ParamEyeRSmile");
  model.loadParameters();
  overlay.apply(model, 1, 1 / 60, closedSmile);
  const smileIndex = findRealParameterIndex(model, CubismFramework.getIdManager().getId("ParamEyeRSmile"));
  assert.equal(heldSmile, model.getParameterMaximumValue(smileIndex));
  assert.equal(value("ParamEyeRSmile"), heldSmile, "a held closed smile stays visible after the eyes stop closing");
  model.loadParameters();
  assert.deepEqual(pose(), baked, "procedural values never change the saved motion pose");
  console.log("PASS: real parameter capabilities, baked idle, reaction protection and isolated pose overlays");

  // Drive the actual mesh, including the mask sources, through the public overlay.
  {
    const rig = KurisuMesh.create(model);
    assert.ok(rig);
    const tilt = { group: "posture", id: "head tilt" } as const;
    const nod = { group: "gesture", id: "nod" } as const;
    const caps = live2dCapabilities(ids, true);
    assert.ok(caps.supports(tilt) && caps.supports(nod));
    assert.ok(!caps.supports({ group: "gesture", id: "wave" }));
    assert.ok(!live2dCapabilities(ids).supports(tilt), "unknown exports keep the stock renderer");
    const dynamic = new Live2DOverlay(true);
    const state: ResolvedState = {
      ...procedural, micro: REST_POSE, preferences: { adult: false, liveliness: "lively" },
      channels: { activity: { group: "activity", id: "thinking" } },
    };
    const advancePose = (seconds: number, priority = 1, fps = 60) => {
      let result: ReturnType<Live2DOverlay["apply"]>;
      for (let i = 0; i < Math.round(seconds * fps); i++) {
        model.loadParameters();
        result = dynamic.apply(model, priority, 1 / fps, state);
        model.update();
      }
      return result;
    };
    const short = advancePose(1)!;
    assert.ok(short.roll > 0.45 && short.left > short.right);
    assert.equal(value("Param6"), baked[ids.indexOf("Param6")], "brief thoughts stay hands-free");
    const long = advancePose(1)!;
    assert.ok(value("Param6") >= 3.99, "Lively settles into the authored chin pose");
    const vertices = model.getDrawableVertices;
    const dirty = model.getDrawableDynamicFlagVertexPositionsDidChange;
    const snapshot = Array.from({ length: model.getDrawableCount() }, (_, i) => model.getDrawableVertices(i).slice());
    const draw = () => {
      let count = 0;
      rig.draw(long, () => {
        for (let i = 0; i < snapshot.length; i++) {
          const transformed = model.getDrawableVertices(i);
          assert.equal(transformed.length, snapshot[i].length);
          assert.ok(transformed.every(Number.isFinite));
          if (transformed.some((v, j) => v !== snapshot[i][j])) count++;
          assert.ok(model.getDrawableDynamicFlagVertexPositionsDidChange(i));
        }
        assert.ok(count > 40);
        const index = model.getModel().drawables.ids.indexOf("nose");
        assert.notDeepEqual(model.getDrawableVertices(index), snapshot[index]);
      });
    };
    draw();
    draw();
    assert.throws(() => rig.draw(long, () => { throw new Error("draw interrupted"); }), /draw interrupted/);
    assert.equal(model.getDrawableVertices, vertices);
    assert.equal(model.getDrawableDynamicFlagVertexPositionsDidChange, dirty);
    snapshot.forEach((data, i) => assert.deepEqual(model.getDrawableVertices(i), data, "no Core vertex drift"));
    state.channels = { gesture: nod };
    assert.ok(advancePose(0.4)!.pitch < -0.55);
    assert.ok(Math.abs(advancePose(1)!.pitch) < 0.05, "held nod finishes once");
    state.channels = { posture: tilt, gaze: { group: "gaze", target: "away L" } };
    dynamic.reset();
    const at30 = { ...advancePose(0.8, 1, 30)! };
    dynamic.reset();
    const at60 = advancePose(0.8)!;
    assert.ok(at60.yaw < -0.35 && at60.roll > 0.65);
    assert.ok(Math.abs(at30.yaw - at60.yaw) < 0.025 && Math.abs(at30.roll - at60.roll) < 0.025);
    assert.equal(advancePose(0.3, 2), undefined, "touch clips take full control");
    assert.deepEqual(pose(), baked);
    advancePose(0.6);
    state.preferences = overlayState.preferences;
    assert.equal(advancePose(0.3), undefined, "Off hands the renderer unmodified buffers");
    assert.deepEqual(pose(), baked);
    console.log("PASS: articulated model, hand timing, gesture lifetime, mask refresh, frame rates and draw recovery");
  }

  // Use the real preloaded model and player behind the controller seam, without WebGL.
  const live = new Live2DBackend();
  const testKurisu = new KurisuModel({} as WebGLRenderingContext);
  Object.assign(testKurisu, { _model: model, ready: true, motions: player, mouthOpenIndex: mouthIndex });
  let playedMotion = "";
  let lips = -1;
  Object.assign(live, {
    caps: live2dCapabilities(ids),
    controller: {
      get motionPriority() { return testKurisu.motionPriority; },
      playMotion(group: string) { playedMotion = group; return testKurisu.playMotion(group); },
      resetMotion() { testKurisu.resetMotion(); },
      setSpeaking(speaking: boolean) { testKurisu.setSpeaking(speaking); },
      setLipSyncValue(level: number) { lips = level; testKurisu.setLipSyncValue(level); },
    },
  });
  const director = new AvatarDirector(live, () => 0);
  const speech = director.openSource("speech", null);
  speech.replace(0, [{ group: "speech", speaking: true, level: 0 }]);
  const speechChannels = director.frame(0.016).channels;
  let changes = 0;
  const unsub = director.subscribe(() => changes++);
  live.setSpeechLevel(0.35);
  live.setSpeechLevel(0.7);
  assert.equal(director.frame(0.016).channels, speechChannels, "amplitude keeps the current resolution cache");
  assert.equal(lips, 0.7);
  assert.equal(changes, 0, "amplitude never calls director listeners");
  unsub();

  const menuSource = await readFile(new URL("../../backend/touch_menu.py", import.meta.url), "utf8");
  const tiers = Object.fromEntries([...menuSource.matchAll(/^([A-Z_]+) = (\d+)$/gm)]
    .map(([, name, floor]) => [name, Number(floor)]));
  const metadata: TouchMenuMetadata = { hidden_trust: tiers.HIDDEN_TRUST,
    items: Object.fromEntries([...menuSource.matchAll(/"([a-z_]+)": MenuItem\(([A-Z_]+),/g)]
      .map(([, id, tier]) => [id, { min_trust: tiers[tier], tier: null }])) };
  const menuItems = Object.keys(TOUCH_MENU_TUNABLES.items) as MenuItemId[];
  assert.equal(Object.keys(metadata.items).length, menuItems.length);
  assert.ok(menuItems.every((id) => Number.isFinite(metadata.items[id]?.min_trust)));
  const touch = director.openSource("touch", null);
  let sequence = 0;
  const verifyTouch = (cue: ReturnType<typeof makeTouchCue>, expectedMotion: string) => {
    testKurisu.resetMotion();
    assert.equal(touch.pulse(++sequence, cue), "started", cue.legacySpot);
    assert.equal(playedMotion, expectedMotion, cue.legacySpot);
  };
  for (const adult of [false, true]) {
    director.setPreferences({ adult, liveliness: "off" });
    for (const spot of Object.keys(interactions) as InteractionName[]) {
      verifyTouch(makeTouchCue(spot, "quick", interactions[spot].motion), interactions[spot].motion);
      verifyTouch(makeTouchCue(spot, "hold_start", HOLD_MOTION), HOLD_MOTION);
      verifyTouch(makeTouchCue(spot, "hold_release", HOLD_MOTION), HOLD_MOTION);
    }
    for (const id of menuItems) {
      if (!adult && metadata.items[id]!.min_trust === metadata.hidden_trust) continue;
      const spot: MenuSpot = `menu:${id}`;
      const motion = menuItemForSpot(spot)!.motion;
      verifyTouch(makeTouchCue(spot, "quick", motion, metadata), motion);
      verifyTouch(makeTouchCue(spot, "hold_release", HOLD_MOTION, metadata), HOLD_MOTION);
    }
  }
  const intimate = makeTouchCue("menu:lips_kiss", "quick", "TapReaction", metadata);
  assert.equal(cueRating(intimate), "adult");
  assert.equal(generalTouchSpot(intimate), "left_cheek");
  const general = makeTouchCue(generalTouchSpot(intimate), "quick", "PokeReaction");
  assert.equal(cueRating(general), "general");
  verifyTouch(general, "PokeReaction");
  testKurisu.update(0.12);
  const reactionPose = pose();
  director.setScene(1);
  assert.deepEqual(pose(), reactionPose, "a scene change leaves the current model pose intact");
  assert.equal(player.priority, 2, "a scene change keeps the general reaction playing");
  assert.equal(internal.speaking, true, "a scene reset does not stop speech");

  testKurisu.resetMotion();
  const nextTouch = director.openSource("touch", 1);
  assert.equal(nextTouch.pulse(0, intimate), "started");
  assert.equal(player.priority, 2);
  director.setPreferences({ adult: false, liveliness: "off" });
  assert.equal(player.priority, 1, "revoking adult content stops the adult-rated clip");
  console.log("PASS: direct and menu touch clips, scene continuity, adult revocation, and lip-sync isolation");

  player.release();
  player.release();
  assert.equal(player.playMotion("Wave"), "not-ready");
  console.log("PASS: preload, actual model updates, one-shot reaction, idle recovery, repeat clicks, new groups, disposal");

  // Destroy while a fetch is pending: no model or GPU work may resume afterward.
  globalThis.fetch = (_input, init) => new Promise((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => reject(init.signal!.reason), { once: true });
  });
  const pendingModel = new KurisuModel({} as WebGLRenderingContext);
  const loading = pendingModel.load("http://assets/kurisu.model3.json");
  pendingModel.release();
  pendingModel.release();
  await assert.rejects(loading, { name: "AbortError" });
  assert.equal(pendingModel.playMotion("TapReaction"), "not-ready");
  console.log("PASS: destruction cancels pending model loading");
} finally {
  player.release();
  moc.deleteModel(model);
  moc.release();
  settings.release();
  CubismFramework.dispose();
  globalThis.fetch = originalFetch;
}
