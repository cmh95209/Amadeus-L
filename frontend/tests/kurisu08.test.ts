import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { CubismModel } from "@framework/model/cubismmodel";
import { blushAmount, modelPath, appearance } from "../src/kurisu04/appearance";
import { coatOrder } from "../src/kurisu04/coatOrder";
import { fitSleeve, RestPose } from "../src/kurisu04/RestPose";
import { performances, reaction08 } from "../src/kurisu04/undertone";
import { faceFor, loadFaces } from "../src/kurisu04/faces";

const folder = new URL("../public/live2d/Kurisu08/", import.meta.url);
const bytes = (file: string) => readFileSync(new URL(file, folder));
const json = (file: string) => JSON.parse(bytes(file).toString());
const original = json("../Kurisu04/Kurisu04.model3.json").FileReferences;

// Loading both rigs in succession must not leak 08 expressions into 04.
const previousFetch = globalThis.fetch;
try {
  globalThis.fetch = async path => new Response(readFileSync(new URL("../public" + String(path), import.meta.url)));
  const signal = new AbortController().signal;
  const newRig = await loadFaces("/live2d/Kurisu04/", signal, "08");
  const oldRig = await loadFaces("/live2d/Kurisu04/", signal, "04");
  assert.equal(newRig.size, oldRig.size + 4);
  for (const [id, face] of [["skeptical", "Really"], ["confused", "Really"], ["irritated", "Enough"],
    ["exasperated", "Enough"], ["relieved", "Relief"]] as const) {
    const emotion = { group: "emotion", id, strength: 0.4 } as const;
    assert.deepEqual(faceFor({ emotion }, newRig), { face, strength: 0.4 });
    assert.ok(!oldRig.has(face));
    assert.equal(faceFor({ emotion, activity: { group: "activity", id: "thinking" } }, newRig).face, "thinking");
  }
  const activity = { group: "activity", id: "listening" } as const;
  assert.equal(faceFor({ activity }, newRig).face, "Listening");
  assert.ok(!oldRig.has("Listening"));
  assert.equal(faceFor({ emotion: { group: "emotion", id: "irritated" } }, oldRig).face, "annoyed");
  for (const rig of [oldRig, newRig]) for (const id of ["sad", "worried"] as const) {
    assert.ok(rig.get(id)?.Parameters.length);
    assert.equal(faceFor({ emotion: { group: "emotion", id } }, rig).face, id);
  }
} finally {
  globalThis.fetch = previousFetch;
}

assert.equal(blushAmount("clear", 1, false), 0);
assert.ok(blushAmount("soft", 0, true) < blushAmount("warm", 0, true));
assert.equal(reaction08({ group: "activity", id: "listening" }), "Listening");
assert.equal(reaction08({ group: "emotion", id: "skeptical" }), "Really");
assert.equal(reaction08({ group: "reaction", id: "greeting" }), "There");
assert.equal(reaction08({ group: "reaction", id: "poke" }), undefined);
assert.equal(modelPath({ ...appearance(), edition: "04" }), "/live2d/Kurisu04/Kurisu04.model3.json");
for (const outfit of ["buttoned", "coat", "jacket"] as const) {
  const name = modelPath({ ...appearance(), edition: "08", outfit }).split("/").pop()!;
  const refs = json(name).FileReferences;
  assert.equal(refs.Textures.length, 1);
  const atlas = bytes(refs.Textures[0]);
  assert.equal(atlas.readUInt32BE(16), 4096);
  assert.equal(atlas.readUInt32BE(20), 4096);
  assert.equal(json(refs.Physics).PhysicsSettings.length, 15);
  const clips = Object.values(refs.Motions).flat() as { File: string }[];
  assert.equal(new Set(clips.map(f => f.File)).size, 34);
  for (const key of Object.keys(original.Motions)) {
    assert.deepEqual(refs.Motions[key].map((f: {File: string}) => f.File.replace("../Kurisu04/", "")),
      original.Motions[key].map((f: {File: string}) => f.File));
  }
  for (const clip of clips) assert.ok(json(clip.File).Meta.Duration > 0);
  for (const expression of refs.Expressions) assert.ok(json(expression.File).Parameters.length > 0);
  for (const key of Object.keys(performances)) {
    const motion = json(refs.Motions[key][0].File);
    const vocal = motion.Curves.some(({ Id }: { Id: string }) => /^Param(MouthOpenY|[AIUEO]|LipPose|Silence)$/.test(Id));
    assert.equal(vocal, key === "SecondTake");
  }

  const moc = Live2DCubismCore.Moc.fromArrayBuffer(Uint8Array.from(bytes(refs.Moc)).buffer);
  assert.ok(moc);
  const rig = Live2DCubismCore.Model.fromMoc(moc);
  assert.ok(rig);
  try {
    rig.update();
    assert.equal(rig.parameters.ids.length, 67);
    assert.ok(rig.parameters.ids.includes("ParamBlush"));
    const ids = rig.drawables.ids;
    const model = new CubismModel(rig);
    const pose = new RestPose(model, outfit !== "jacket");
    for (const side of ["L", "R"]) {
      for (const part of ["Wrist_cuff", "Palm", "Thumb", "Index", "Middle", "Ring", "Little", "Outer_sweep"]) {
        assert.ok(ids.includes(part + "_" + side));
      }
      if (outfit === "jacket") continue;
      const raw = rig.getRenderOrders();
      const before = raw.slice();
      const order = coatOrder(ids, raw);
      assert.deepEqual(raw, before);
      assert.deepEqual(order.slice().sort(), raw.slice().sort());
      const rank = (part: string) => order[ids.indexOf(part + "_" + side)];
      assert.ok(rank("Inner_coat") < rank("Palm") && rank("Palm") < rank("Wrist_cuff"));
      assert.ok(rank("Inner_coat") < rank("Sleeve_bridge") && rank("Sleeve_bridge") < rank("Jacket"));
      assert.ok(rank("Jacket") < rank("Lower_sheen") && rank("Lower_sheen") < rank("Sleeve_lower"));
      // A waist-weighted upper sleeve used to expose the rectangular
      // bridge. Check the shared bend against each actual mesh on both rigs.
      for (const part of ["Sleeve_bridge", "Jacket", "Lower_sheen", "Sleeve_lower", "Wrist_cuff"]) {
        const i = ids.indexOf(part + "_" + side);
        const expected = rig.drawables.vertexPositions[i].slice();
        fitSleeve(expected, side === "L" ? 1 : -1, "coat");
        assert.deepEqual(model.getDrawableVertices(i), expected, outfit + " " + ids[i]);
      }
      const panel = ids.indexOf("Inner_coat_" + side);
      assert.equal(model.getDrawableVertices(panel), rig.drawables.vertexPositions[panel]);
    }
    pose.release();
    const upper = ids.indexOf("Jacket_L");
    assert.equal(model.getDrawableVertices(upper), rig.drawables.vertexPositions[upper]);
  } finally {
    rig.release();
    moc._release();
  }
}
console.log("PASS: Kurisu 08 rigs, native coat layers, motion and voice compatibility");
