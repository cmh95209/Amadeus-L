import type { CubismModel } from "@framework/model/cubismmodel";

const hands = new Set(["Palm", "Wrist_skin", "Thumb", "Index", "Middle", "Ring", "Little"]);
const sleeves = new Set([
  "Wrist_cuff", "Rib_light", "Cuff_inside", "Cuff_cast", "Sleeve_lower", "Sleeve_bridge",
  "Jacket", "Lower_sheen", "Rolled_edge", "Cuff_light", "Buckle", "Band", "Metal_glint",
  "Inner_coat", "Shirtsleeve", "Shoulder_crease", "Tuck", "Arm_seam",
  "Velvet_sleeve", "Elbow_pleats", "Fur_cuff",
]);
const backHair = new Set(["Outer_sweep", "Inner_lock", "Ribbon", "Silk", "Nape"]);
const clamp = (n: number) => Math.max(0, Math.min(1, n));

// Model units. Increasing x is the character's left. Fall off to zero at
// the shoulder and move the forearm and cuff together through the elbow.
const wristX = 0.303, wristY = 0.05;
const inset = 0.086, drop = 0.014;
type SleeveFit = "full" | "waist" | "coat";
export function fitSleeve(xy: Float32Array, side: number, fit: SleeveFit = "full") {
  for (let k = 0; k < xy.length; k += 2) {
    const x = side * xy[k], y = xy[k + 1];
    const t = clamp((0.68 - y) / (0.68 - wristY));
    let w = t * t * (1.45 - 0.45 * t);
    if (fit === "coat") {
      // Ease the elbow away from the waist, fading back to the exact
      // hand offset above the cuff. All overlapping layers bend together.
      const u = clamp((y - 0.11) / (0.30 - 0.11));
      w *= 1 - 0.32 * u * u * (3 - 2 * u);
    }
    const lateral = fit === "waist" ? clamp((x - 0.16) / 0.095) : 1;
    xy[k] -= side * inset * w * lateral;
    xy[k + 1] -= drop * w * lateral + 0.16 * (x - wristX) * clamp((0.23 - y) / 0.15);
  }
}

// Coordinates on either hand in thousandths of a canvas width. Positive u
// points in toward the hip, positive v goes down along the fingers.
function shape(id: string, u: number, v: number, side: number) {
  const left = side > 0;
  const ramp = (a: number, b: number) => clamp((v - a) / (b - a));
  if (id === "Palm" || id === "Index") {
    // Part of the index is painted on the palm. Give both the same arc.
    u += 4 * ramp(47, 75) + 5 * ramp(73, 94) - 9.5 * ramp(95, 143);
    u += 3.4 * ramp(57, 90) + (left ? 1.1 : 2.8) * ramp(97, 123);
    // Align the two painted contours at the knuckle and tuck the inside
    // edge beneath the thumb. Leave the wrist attachment untouched.
    if (id === "Index") {
      const inside = clamp((u + 22) / 17);
      u += (6.6 * inside - 1.2) * (1 - ramp(70, 92));
    } else {
      u += 4.2 * ramp(49, 66) * (1 - ramp(67, 86));
    }
    v -= 3 * ramp(110, 145);
  } else if (id === "Thumb") {
    u += 0.19 * Math.max(0, v - 40) - 2 * (1 - ramp(28, 46));
    u -= (left ? 6 : 4) * ramp(42, 92);
    v += 8 * (1 - ramp(23, 53)) - 10.5 * ramp(55, 108);
  } else if (id === "Little") {
    const x = u + 20, y = v - 94;
    u = 7 - 0.22 * x - 0.94 * y;
    v = 73 + 1.15 * x - 0.16 * y;
    // Nest the little finger behind the ring finger.
    u -= 1.5 * ramp(78, 105) + (left ? 1.7 : 0.8) * ramp(100, 116);
    v += 9 * ramp(78, 116);
  } else if (id === "Middle" || id === "Ring") {
    const middle = id === "Middle";
    const x = u + (middle ? 21 : 11);
    const y = v - 108;
    const angle = (middle ? 0.55 : 0.71) * ramp(94, 121);
    const c = Math.cos(angle), s = Math.sin(angle);
    u = (middle ? -5.5 : 6) + c * x - s * y;
    v = 108 + (s * x + c * y) * (middle ? 0.90 : 0.98) - (middle ? 5 * ramp(68, 145) : 0);
    // The two ring meshes have different grids. Match their resting
    // contours separately, keeping the middle fingertip lowest.
    if (middle) {
      u += (left ? 3.3 : 1.8) * ramp(76, 110);
      v -= 2.5 * ramp(115, 152);
    } else {
      if (left) u -= 1.9 * ramp(85, 111) + 4.2 * ramp(109, 140);
      else u -= 0.5 * ramp(113, 141);
      v -= 2 * ramp(103, 142);
    }
  }
  return [u, v];
}

// Canonical coordinates use 4160 px/unit with origin Y at 4900 (04 and the first
// three 08 rigs). Holly uses 7680 px/unit with origin Y at 5175 (+550 px for her hat).
type ModelFrame = { scale: number; shiftY: number };
function modelFrame(model: CubismModel): ModelFrame {
  const info = model.getModel().canvasinfo;
  return { scale: info.PixelsPerUnit / 4160, shiftY: (info.CanvasOriginY - 4900) / 4160 };
}
function toCanonical(xy: Float32Array, frame: ModelFrame) {
  if (frame.scale === 1 && frame.shiftY === 0) return;
  for (let k = 0; k < xy.length; k += 2) {
    xy[k] *= frame.scale;
    xy[k + 1] = xy[k + 1] * frame.scale + frame.shiftY;
  }
}
function fromCanonical(xy: Float32Array, frame: ModelFrame) {
  if (frame.scale === 1 && frame.shiftY === 0) return;
  for (let k = 0; k < xy.length; k += 2) {
    xy[k] /= frame.scale;
    xy[k + 1] = (xy[k + 1] - frame.shiftY) / frame.scale;
  }
}

// Use the same attachment point as the lab coat. Read the live cuff each
// frame so body sway and independent wrist animations travel with the hand.
class Wrist {
  private readonly cuff: number;
  private readonly vertex: number;
  private readonly offsetX: number;
  private readonly offsetY: number;
  private x = 0;
  private y = 0;
  private readonly palm: number;
  private readonly neutralAngle: number;
  private c = 1;
  private s = 0;
  private readonly cos = Math.cos(0.82);
  private readonly sin = Math.sin(0.82);

  constructor(private model: CubismModel, private side: number, private readonly frame: ModelFrame) {
    this.palm = model.getModel().drawables.ids.indexOf(side > 0 ? "Palm_L" : "Palm_R");
    this.neutralAngle = this.angle();
    this.cuff = model.getModel().drawables.ids.indexOf(side > 0 ? "Wrist_cuff_L" : "Wrist_cuff_R");
    const xy = model.getDrawableVertexPositions(this.cuff);
    let nearest = Infinity, vertex = 0;
    for (let k = 0; k < xy.length; k += 2) {
      const cx = xy[k] * frame.scale, cy = xy[k + 1] * frame.scale + frame.shiftY;
      const distance = (cx - side * wristX) ** 2 + (cy - wristY) ** 2;
      if (distance < nearest) { nearest = distance; vertex = k; }
    }
    this.vertex = vertex;
    this.offsetX = wristX - side * xy[vertex] * frame.scale;
    this.offsetY = wristY - (xy[vertex + 1] * frame.scale + frame.shiftY);
  }

  private angle() {
    // Opposite corners of this rig's palm grid move with the wrist.
    const p = this.model.getDrawableVertexPositions(this.palm);
    return Math.atan2(p[p.length - 1] - p[1], this.side * (p[p.length - 2] - p[0]));
  }

  update() {
    const angle = this.angle() - this.neutralAngle;
    this.c = Math.cos(angle);
    this.s = Math.sin(angle);
    const xy = this.model.getDrawableVertexPositions(this.cuff);
    this.x = this.side * xy[this.vertex] * this.frame.scale + this.offsetX;
    this.y = xy[this.vertex + 1] * this.frame.scale + this.frame.shiftY + this.offsetY;
  }

  // Calculate corrections once in the neutral hand's local axes. Each
  // frame they rotate with the palm, retaining the authored finger curl.
  bind(id: string, neutral: Float32Array, xy: Float32Array) {
    const delta = new Float32Array(neutral.length);
    for (let k = 0; k < neutral.length; k += 2) {
      const dx = this.side * neutral[k] * this.frame.scale - wristX;
      const dy = neutral[k + 1] * this.frame.scale + this.frame.shiftY - wristY;
      const u = -840 * (this.cos * dx + this.sin * dy);
      const v = 960 * (this.sin * dx - this.cos * dy);
      const [a, b] = shape(id, u, v, this.side);
      delta[k] = (a - u) / 840;
      delta[k + 1] = (b - v) / 960;
    }
    return () => this.turn(xy, delta);
  }

  private turn(xy: Float32Array, delta: Float32Array) {
    const { side, x, y, cos, sin } = this;
    for (let k = 0; k < xy.length; k += 2) {
      const dx = side * xy[k] - x, dy = xy[k + 1] - y;
      const du = this.c * delta[k] - this.s * delta[k + 1];
      const dv = this.s * delta[k] + this.c * delta[k + 1];
      xy[k] = side * (x - inset + 0.84 * (cos * dx + sin * dy - du));
      xy[k + 1] = y - drop + 0.96 * (cos * dy - sin * dx - dv);
    }
  }
}

function tuckHair(xy: Float32Array) {
  for (let k = 0; k < xy.length; k += 2) {
    const t = clamp((0.75 - xy[k + 1]) / 0.40);
    xy[k] *= 1 - 0.46 * t * t * (3 - 2 * t);
  }
}

// Stage the adjusted vertices outside Cubism's buffers. Both the mask
// pass and the color pass see the same geometry, with no drift over time.
export class RestPose {
  private readonly original: CubismModel["getDrawableVertices"];
  readonly handIndices: number[] = [];
  private readonly frame: ModelFrame;
  private readonly arms: Wrist[];
  private readonly buffers = new Map<number, Float32Array>();
  private readonly edits: { index: number; xy: Float32Array; apply: () => void }[] = [];

  constructor(private model: CubismModel, nativeCoat: boolean | "holly" = false) {
    this.frame = modelFrame(model);
    this.arms = [new Wrist(model, -1, this.frame), new Wrist(model, 1, this.frame)];
    const coatFit = nativeCoat === true || nativeCoat === "holly";
    model.getModel().drawables.ids.forEach((name, index) => {
      const id = name.replace(/_[LR]$/, "");
      const side = name.endsWith("_L") ? 1 : -1;
      const arm = this.arms[side > 0 ? 1 : 0];
      // On both 08 coats Inner_coat is a torso panel. Jacket is the
      // upper sleeve and must follow Sleeve_bridge and Sleeve_lower.
      if (coatFit && id === "Inner_coat") return;
      const sleeve = sleeves.has(id);
      const hand = hands.has(id);
      if (!sleeve && !hand && !backHair.has(id)) return;
      if (hand) this.handIndices.unshift(index);
      const xy = new Float32Array(model.getDrawableVertexPositions(index).length);
      this.buffers.set(index, xy);
      const keepWaist = ["Jacket", "Lower_sheen", "Inner_coat", "Shirtsleeve"].includes(id);
      const fit = coatFit ? "coat" : keepWaist ? "waist" : "full";
      const apply = sleeve ? () => fitSleeve(xy, side, fit) : hand ? arm.bind(id, model.getDrawableVertexPositions(index), xy) : () => tuckHair(xy);
      this.edits.push({ index, xy, apply });
    });
    // The clipping manager queries the model before drawMeshWebGL, so
    // supply posed bounds there too. Raw core positions remain untouched.
    this.original = model.getDrawableVertices;
    model.getDrawableVertices = i => this.buffers.get(i) ?? this.original.call(model, i);
    this.update();
  }

  release() {
    this.model.getDrawableVertices = this.original;
  }

  update() {
    for (const arm of this.arms) arm.update();
    for (const edit of this.edits) {
      edit.xy.set(this.model.getDrawableVertexPositions(edit.index));
      toCanonical(edit.xy, this.frame);
      edit.apply();
      fromCanonical(edit.xy, this.frame);
    }
  }
}
