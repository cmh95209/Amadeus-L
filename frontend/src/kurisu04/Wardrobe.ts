import type { CubismModel } from "@framework/model/cubismmodel";
import type { CubismRenderer_WebGL } from "@framework/rendering/cubismrenderer_webgl";
import { appearance, type Finish } from "./appearance";
import { coatAtlas, density, pieces, size } from "./coatArt";
import { fitHollyCoat, fitNativeCoat } from "./coatOrder";
import { fitSleeve, RestPose } from "./RestPose";

type Point = { x: number; y: number };
type Piece = keyof typeof pieces;
type Pin = { mesh: number; vertex: number; x: number; y: number; delta: Point };
type Sample = { a: Point; b: Point; c: Point; d: Point; u: number; v: number };
const clamp = (n: number) => Math.max(0, Math.min(1, n));

// Bind in the neutral pose. Follow actual deformed vertices, including the
// rig's native physics, so a shoulder and a wrist can move independently.
class Cloth {
  readonly view: CubismModel;
  private base: Float32Array;
  private xy: Float32Array;
  private readonly sleeveSide: number;
  private samples: Sample[] = [];
  private pins: Pin[] = [];

  constructor(private model: CubismModel, kind: Piece, side = 1) {
    const region = pieces[kind];
    const sleeve = kind === "sleeve";
    this.sleeveSide = sleeve ? side : 0;
    const cols = sleeve ? 9 : 18, rows = sleeve ? 28 : 38;
    const n = (cols + 1) * (rows + 1);
    this.base = new Float32Array(n * 2);
    this.xy = new Float32Array(n * 2);
    const uv = new Float32Array(n * 2), triangles = new Uint16Array(cols * rows * 6);
    const pin = (name: string, x: number, y: number) => {
      const mesh = model.getModel().drawables.ids.indexOf(name);
      if (mesh < 0) throw new Error("Missing garment attachment " + name);
      const vertices = model.getDrawableVertexPositions(mesh);
      let best = Infinity, vertex = 0;
      for (let k = 0; k < vertices.length; k += 2) {
        const distance = (vertices[k] - x) ** 2 + (vertices[k + 1] - y) ** 2;
        if (distance < best) { best = distance; vertex = k; }
      }
      const delta = { x: 0, y: 0 };
      this.pins.push({ mesh, vertex, x: vertices[vertex], y: vertices[vertex + 1], delta });
      return delta;
    };
    const anchors = (s: number) => {
      const suffix = s > 0 ? "_L" : "_R";
      return sleeve ? [
        [0.72, pin("White_shirt", s * 0.154, 0.71)],
        [0.51, pin("Rolled_edge" + suffix, s * 0.188, 0.54)],
        [0.29, pin("Jacket" + suffix, s * 0.225, 0.29)],
        [0.05, pin("Wrist_cuff" + suffix, s * 0.303, 0.05)],
      ] as const : [
        [0.73, pin("White_shirt", s * 0.123, 0.708)],
        [0.50, pin("Blouse_front", s * 0.105, 0.50)],
        [0.22, pin("Belt", s * 0.13, 0.22)],
        [-0.11, pin("Coattail" + suffix, s * 0.221, -0.061)],
        [-0.38, pin("Hem_turn" + suffix, s * 0.25, -0.12)],
      ] as const;
    };
    const left = anchors(sleeve ? side : -1), right = sleeve ? left : anchors(1);
    let t = 0;
    for (let r = 0; r <= rows; r++) {
      const localY = region.top + r / rows * (region.bottom - region.top);
      const y = 0.75 - localY / 1000;
      let k = 0;
      while (k + 2 < left.length && y < left[k + 1][0]) k++;
      const v = clamp((left[k][0] - y) / (left[k][0] - left[k + 1][0]));
      for (let j = 0; j <= cols; j++) {
        const localX = region.left + j / cols * (region.right - region.left);
        const x = side * localX / 1000;
        const i = r * (cols + 1) + j;
        this.base[2 * i] = x; this.base[2 * i + 1] = y;
        uv[2 * i] = (region.origin + localX) * density / size;
        uv[2 * i + 1] = 1 - (50 + localY) * density / size;
        const u = sleeve ? 0 : clamp(0.5 + x / (y > 0.2 ? 0.32 : 0.44));
        this.samples.push({ a: left[k][1], b: right[k][1], c: left[k + 1][1], d: right[k + 1][1], u, v });
        if (j < cols && r < rows) {
          const next = i + cols + 1;
          triangles.set([i, next, i + 1, i + 1, next, next + 1], t);
          t += 6;
        }
      }
    }
    // Use the same Cubism shader, viewport, matrices and alpha convention as
    // the character. Only the garment's geometry and atlas are substituted.
    this.view = Object.create(model);
    this.view.getDrawableVertexIndexCount = () => triangles.length;
    this.view.getDrawableVertexIndices = () => triangles;
    this.view.getDrawableVertices = () => this.xy;
    this.view.getDrawableVertexUvs = () => uv;
    this.view.getDrawableVertexCount = () => n;
    this.view.getDrawableOpacity = () => 1;
    this.view.getDrawableTextureIndex = () => 1;
  }

  update() {
    for (const p of this.pins) {
      const xy = this.model.getDrawableVertexPositions(p.mesh);
      p.delta.x = xy[p.vertex] - p.x;
      p.delta.y = xy[p.vertex + 1] - p.y;
    }
    for (let i = 0; i < this.samples.length; i++) {
      const { a, b, c, d, u, v } = this.samples[i];
      const offset = 2 * i;
      this.xy[offset] = this.base[offset] + (a.x + (b.x - a.x) * u) * (1 - v) + (c.x + (d.x - c.x) * u) * v;
      this.xy[offset + 1] = this.base[offset + 1] + (a.y + (b.y - a.y) * u) * (1 - v) + (c.y + (d.y - c.y) * u) * v;
    }
    if (this.sleeveSide) fitSleeve(this.xy, this.sleeveSide);
  }
}

// Preserve the face lines, pupil, and hair silhouettes. Tint and gloss have
// independent drawable IDs in this model, even at zero ParamCheek.
const attenuation = new Map<string, number>([
  ["Hatching", 0], ["Peach", 0.14], ["Warmth", 0.52], ["Dew", 0.09], ["Cheek_rise", 0.28],
  ["Lip_sheen", 0.06], ["Lip_light", 0.15], ["Lip_tint", 0.36], ["Nose_light", 0.31],
  ["Wet_line", 0.37], ["Glimmer", 0.5], ["Prism", 0.17], ["Iris_light", 0.67],
  ["Catchlights", 0.78], ["Lid_glint", 0.46], ["Reflection", 0.55], ["Pin_light", 0.4],
  ["Lateral_gloss", 0.34], ["Center_reflection", 0.24], ["Fringe_silk", 0.5], ["Wave_glint", 0.35],
  ["Copper_rim", 0.65], ["Light_strand", 0.50], ["Silk_light", 0.37], ["Silk_flash", 0.41],
  ["Knot_flash", 0.49], ["Clasp_light", 0.42], ["Lower_sheen", 0.51], ["Shorts_shine", 0.19],
  ["Patella_light", 0.35], ["Toe_spark", 0.14], ["Toe_light", 0.28], ["Shaft_light", 0.23],
]);
const replaced = new Set([
  "Hem_turn", "Coattail", "Hem_rib", "Hem_back", "Sleeve_bridge", "Inner_coat", "Shirtsleeve",
  "Shoulder_crease", "Tuck", "Jacket", "Lower_sheen", "Coat_turn", "Jacket_return_shadow",
  "Cuff_inside", "Sleeve_lower", "Wrist_cuff", "Cuff_cast", "Rib_light", "Band", "Buckle",
  "Metal_glint", "Rolled_edge", "Cuff_light", "Arm_seam", "Pocket", "Pocket_welt",
]);
type Tone = [number, number, number, number, number, number];
function tone(id: string): Tone | undefined {
  if (/^(Face_base|Ear|Neck_base|Palm|Thumb|Index|Middle|Ring|Little|Wrist_skin)$/.test(id))
    return [0.997, 0.99, 0.994, 0.015, 0.019, 0.024];
  if (/^(Bangs|Crown_base|Temple|Temple_bang|Cheek_lock|Long_bang|Shoulder_wave|Nape|Inner_lock|Outer_sweep|Silk|Ribbon|Wave_tail)$/.test(id))
    return [0.87, 0.87, 0.92, 0.034, 0.035, 0.045];
  if (/^(White_shirt|Shirtsleeve|Blouse_front|Blouse_tuck|Point|Under_collar)$/.test(id))
    return [0.928, 0.946, 0.974, 0.014, 0.018, 0.03];
  if (/^(Leather|Boot_rim|Shorts_body|Shin|Thigh|Inner_flap|Outer_flap)$/.test(id))
    return [0.84, 0.87, 0.92, 0.043, 0.049, 0.068];
  if (/^(Iris|Pupil)$/.test(id)) return [0.80, 0.84, 0.92, 0, 0, 0];
  return undefined;
}

export class Wardrobe {
  private readonly normal: CubismRenderer_WebGL["drawMeshWebGL"];
  private readonly hidden = new Set<number>();
  private readonly layers = new Map<number, Cloth[]>();
  private readonly tones = new Map<number, Tone>();
  private texture?: WebGLTexture;
  private finish?: Finish;
  private coat = false;
  private readonly pose: RestPose;

  private readonly releaseOrder?: () => void;
  constructor(private gl: WebGLRenderingContext, private renderer: CubismRenderer_WebGL, private model: CubismModel,
    native: "04" | "jacket" | "coat" | "holly" = "04") {
    if (native === "coat") this.releaseOrder = fitNativeCoat(model);
    else if (native === "holly") this.releaseOrder = fitHollyCoat(model);
    const ids = model.getModel().drawables.ids;
    const factors = ids.map(id => attenuation.get(id.replace(/_[LR]$/, "")) ?? 1);
    ids.forEach((name, index) => {
      const id = name.replace(/_[LR]$/, "");
      if (replaced.has(id)) this.hidden.add(index);
      const color = tone(id);
      if (color) this.tones.set(index, color);
    });
    this.pose = new RestPose(model, native === "holly" ? "holly" : native === "coat");
    const handSet = new Set(this.pose.handIndices);
    const sleeves = ids.indexOf("Pocket_welt");
    const shaded: CubismModel = Object.create(model);
    shaded.getDrawableOpacity = i => model.getDrawableOpacity(i) * factors[i];

    // The jacket, shirt pocket and back hem are unmasked, opaque anchors in
    // Kurisu 04's draw order. The original hands, hair and tie stay visible.
    const setup = () => {
      this.layers.set(ids.indexOf("Hem_back"), [new Cloth(model, "back")]);
      this.layers.set(ids.indexOf("Pocket"), [new Cloth(model, "front")]);
      this.layers.set(ids.indexOf("Pocket_welt"), [new Cloth(model, "sleeve", -1), new Cloth(model, "sleeve", 1)]);
      const atlas = coatAtlas();
      const texture = gl.createTexture();
      if (!texture) throw new Error("Could not allocate coat texture");
      this.texture = texture;
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, atlas);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.bindTexture(gl.TEXTURE_2D, null);
      renderer.bindTexture(1, texture);
    };
    try { if (native === "04") setup(); }
    catch (error) {
      if (this.texture) gl.deleteTexture(this.texture);
      this.texture = undefined;
      gl.bindTexture(gl.TEXTURE_2D, null);
      console.warn("Lab coat unavailable. Keeping the original jacket.", error);
    }

    this.normal = renderer.drawMeshWebGL;
    const draw = this.normal.bind(renderer);
    renderer.drawMeshWebGL = (source, i) => {
      if (renderer.isGeneratingMask()) return draw(source, i);
      const posed = this.finish === "reserved" ? shaded : source;
      if (this.coat && handSet.has(i)) return;
      if (this.coat && this.hidden.has(i)) {
        const clothes = this.layers.get(i);
        if (clothes) {
          renderer.setIsCulling(false);
          // The closer wrists overlap the coat. Draw the unmasked hands
          // over its front but underneath the sleeve cuffs.
          if (i === sleeves) {
            renderer.setClippingContextBufferForDrawable(null!);
            for (const hand of this.pose.handIndices) draw(posed, hand);
          }
          for (const layer of clothes) draw(layer.view, i);
        }
        renderer.setClippingContextBufferForDrawable(null!);
        return;
      }
      draw(posed, i);
    };
  }

  prepare() {
    const { outfit, finish } = appearance();
    this.coat = outfit !== "jacket" && !!this.texture;
    this.pose.update();
    if (this.coat) for (const layers of this.layers.values()) for (const layer of layers) layer.update();
    if (this.finish === finish) return;
    this.finish = finish;
    const pipeline = this.model.getOverrideMultiplyAndScreenColor();
    for (const [index, [r, g, b, sr, sg, sb]] of this.tones) {
      pipeline.setDrawableMultiplyColorByRGBA(index, r, g, b);
      pipeline.setDrawableScreenColorByRGBA(index, sr, sg, sb);
      pipeline.setDrawableMultiplyColorEnabled(index, finish === "reserved");
      pipeline.setDrawableScreenColorEnabled(index, finish === "reserved");
    }
  }

  release() {
    this.renderer.drawMeshWebGL = this.normal;
    this.releaseOrder?.();
    this.pose.release();
    if (this.texture) this.gl.deleteTexture(this.texture);
    this.texture = undefined;
    this.layers.clear();
  }
}
