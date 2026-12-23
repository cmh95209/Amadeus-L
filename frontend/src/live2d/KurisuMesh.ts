import type { CubismModel } from "@framework/model/cubismmodel";
import type { PerformancePose } from "./PerformancePose";

// Model-space anchors for the 1381 x 3383 export. Distances are in canvas widths.
const NECK = 0.65;
const EYES = 0.795;
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

function layer(id: string, part: string) {
  if (id === "neck" || id === "back_school") return "neck";
  if (id === "hair_back" || id.startsWith("side_hair")) return "loose";
  if (part === "front_hairs" || id.startsWith("hair_shadow")) return "fringe";
  if (part === "Part5") return id === "ArtMesh3" ? "left" : "right";
  if (id === "head2") return "face";
  if (id === "left_ear" || id === "ArtMesh32") return "ear";
  if (id === "nose") return "nose";
  if (part === "arm_think" && (id === "hand" || id === "sleeve")) return "hand";
  if (part === "labcoat_and_shirt" || part === "arms_iddle_anim" || part === "base_arms" || part === "arm_think") return "body";
  return "feature"; // Eyes, masks, lips, blush and their outlines must agree.
}

type Layer = ReturnType<typeof layer>;
const DEPTH: Record<Layer, number> = {
  body: 0, neck: 0, hand: 0.075, loose: 0.01, fringe: 0.085,
  face: 0.038, ear: -0.016, nose: 0.124, feature: 0.093, left: 0.093, right: 0.093,
};

type Mesh = { layer: Layer; out: Float32Array };

/** Draw-only vertex buffers. Never write to Core's WASM memory or the saved motion pose. */
export class KurisuMesh {
  static create(model: CubismModel): KurisuMesh | undefined {
    const core = model.getModel();
    const { ids } = core.drawables;
    if (core.canvasinfo.CanvasWidth !== 1381 || core.canvasinfo.CanvasHeight !== 3383 ||
        ids.length !== 88 || !["head2", "neck", "hair_back", "front_hair", "eye_r_back2", "ArtMesh3", "ArtMesh2"]
          .every(id => ids.includes(id))) return;
    const meshes = ids.map<Mesh>((id, i) => ({
      layer: layer(id, core.parts.ids[model.getDrawableParentPartIndex(i)]),
      out: new Float32Array(model.getDrawableVertexCount(i) * 2),
    }));
    return new KurisuMesh(model, meshes);
  }

  private constructor(private readonly model: CubismModel, private readonly meshes: Mesh[]) {}

  private readonly vertices = (index: number) => this.meshes[index].out;
  private readonly changed = () => true;

  /** Cubism uses the same accessor for mask bounds, stencil sources and the color pass. */
  draw(pose: PerformancePose | undefined, render: () => void): void {
    if (!pose) return render();
    const m = this.model;
    this.project(pose);
    const read = m.getDrawableVertices;
    const dirty = m.getDrawableDynamicFlagVertexPositionsDidChange;
    try {
      m.getDrawableVertices = this.vertices;
      m.getDrawableDynamicFlagVertexPositionsDidChange = this.changed;
      render();
    } finally {
      m.getDrawableVertices = read;
      m.getDrawableDynamicFlagVertexPositionsDidChange = dirty;
    }
  }

  private project(p: PerformancePose): void {
    const roll = p.roll * 0.113, yaw = p.yaw * 0.166, pitch = p.pitch * 0.134;
    const cr = Math.cos(roll), sr = Math.sin(roll), cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    for (let i = 0; i < this.meshes.length; i++) {
      const { layer, out } = this.meshes[i];
      const src = this.model.getDrawableVertexPositions(i);
      const depth = DEPTH[layer];
      const brow = layer === "left" || layer === "right";
      for (let k = 0; k < src.length; k += 2) {
        const x = src[k], y = src[k + 1];
        // Anchor the coat at the waist. Blend the flexible neck and long locks into the torso.
        const upper = clamp01((y + 0.12) / 0.8);
        const scale = 1 + upper * p.lean * 0.046;
        const weight = layer === "body" ? 0 : layer === "neck" ? clamp01((y - 0.59) / 0.12)
          : layer === "hand" ? clamp01((y - 0.46) / 0.19)
          : layer === "loose" ? clamp01((y - 0.28) / 0.51) : 1;
        let u = x, v = y;
        if (weight > 0) {
          const inner = brow ? (0.08 - Math.abs(x)) / 0.048 : 0;
          const rise = brow ? 0.012 * p[layer] - 0.006 * p.knit * inner : 0;
          // A shallow curved face keeps both eyes on the skull during small turns.
          const z = depth - (layer === "feature" || brow ? 1.65 * x * x : 0);
          const a = x * cy + sy * z;
          const b = (y - EYES + rise) * cp + sp * (z * cy - x * sy) + EYES - NECK;
          u += weight * (a * cr - b * sr - x);
          v += weight * (a * sr + b * cr + NECK - y);
        }
        if (layer === "loose") u += 0.044 * p.hair * clamp01((0.86 - y) / 0.5);
        out[k] = u * scale + 0.014 * upper * p.sway;
        out[k + 1] = 0.72 + (v - 0.72) * scale - 0.009 * upper * p.lean;
      }
    }
  }
}
