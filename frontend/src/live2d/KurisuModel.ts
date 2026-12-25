import { CubismModelSettingJson } from "@framework/cubismmodelsettingjson";
import { CubismFramework } from "@framework/live2dcubismframework";
import { CubismMatrix44 } from "@framework/math/cubismmatrix44";
import { CubismUserModel } from "@framework/model/cubismusermodel";
import type { CubismIdHandle } from "@framework/id/cubismid";
import type { CubismModel } from "@framework/model/cubismmodel";
import { appearance } from "../kurisu04/appearance";
import { Wardrobe } from "../kurisu04/Wardrobe";
import { MotionPlayer } from "./MotionPlayer";
import type { PlayMotionResult } from "./MotionPlayer";
import { loadTexture } from "./textureLoader";
import { KurisuMesh } from "./KurisuMesh";
import type { PerformancePose } from "./PerformancePose";

export type ParameterOverlay = (model: CubismModel, motionPriority: number, dt: number) => PerformancePose | void;

export function findRealParameterIndex(model: CubismModel, id: CubismIdHandle): number {
  const count = model.getParameterCount();
  for (let index = 0; index < count; index++) {
    if (model.getParameterId(index) === id) return index;
  }
  return -1;
}

export function realParameterIds(model: CubismModel): readonly string[] {
  return Array.from({ length: model.getParameterCount() }, (_, index) => model.getParameterId(index).getString());
}

/** Loads the character and delegates animation and texture work. */
export class KurisuModel extends CubismUserModel {
  private settings: CubismModelSettingJson | null = null;
  private readonly motions = new MotionPlayer();
  private nativeRig = false;
  private wardrobe?: Wardrobe;
  afterPhysics?: (model: CubismModel) => void;
  private readonly loading = new AbortController();
  private readonly textures: WebGLTexture[] = [];
  private readonly finalMatrix = new CubismMatrix44();
  private released = false;
  private ready = false;
  private speaking = false;
  private lipSyncValue = 0;
  private mouthOpenIndex = -1;
  private mesh?: KurisuMesh;
  private pose?: PerformancePose;

  get articulated(): boolean { return !!this.mesh; }

  constructor(private readonly gl: WebGLRenderingContext) {
    super();
  }

  async load(modelJsonPath: string): Promise<void> {
    const signal = this.loading.signal;
    const directory = modelJsonPath.slice(0, modelJsonPath.lastIndexOf("/") + 1);
    const json = await this.fetchBuffer(modelJsonPath);
    signal.throwIfAborted();
    this.settings = new CubismModelSettingJson(json, json.byteLength);

    const mocFile = this.settings.getModelFileName();
    if (!mocFile) throw new Error("No Moc file configured in model3.json");
    const moc = await this.fetchBuffer(directory + mocFile);
    signal.throwIfAborted();
    this.loadModel(moc);
    if (!this.getModel()) throw new Error("Cubism could not create the model");
    this.mesh = KurisuMesh.create(this.getModel());
    this.mouthOpenIndex = findRealParameterIndex(this.getModel(), CubismFramework.getIdManager().getId("ParamMouthOpenY"));
    const is08 = /^Kurisu08-(Classic|Open|Buttoned|Holly)\.moc3$/.test(mocFile);
    this.nativeRig = is08 || mocFile === "Kurisu04.moc3";
    if (this.nativeRig) {
      const physics = await this.fetchBuffer(directory + this.settings.getPhysicsFileName());
      signal.throwIfAborted();
      this.loadPhysics(physics, physics.byteLength);
      this._physics.stabilization(this.getModel());
    }
    // Seed the pose restored by the first animation frame.
    this.getModel().saveParameters();

    // Cubism packs 36 distinct masks on one buffer, or 32 per buffer with several.
    // Holly uses 40 masks; overflowing one buffer breaks eye and hair clipping.
    const masks = new Set(
      this.getModel().getModel().drawables.masks
        .filter(mask => mask.length)
        .map(mask => Array.from(mask).sort((a, b) => a - b).join(","))
    );
    const maskBuffers = masks.size <= 36 ? 1 : Math.ceil(masks.size / 32);
    this.createRenderer(this.gl.canvas.width, this.gl.canvas.height, maskBuffers);
    const renderer = this.getRenderer();
    if (this.nativeRig) renderer.setClippingMaskBufferSize(1024);
    renderer.startUp(this.gl);
    for (let index = 0; index < this.settings.getTextureCount(); index++) {
      const file = this.settings.getTextureFileName(index);
      if (!file) continue;
      const texture = is08 && appearance().quality === "8k"
        ? await this.highResolutionTexture(directory, file, signal)
        : await loadTexture(this.gl, directory + file, signal);
      if (signal.aborted) {
        this.gl.deleteTexture(texture);
        signal.throwIfAborted();
      }
      this.textures.push(texture);
      renderer.bindTexture(index, texture);
    }
    renderer.setIsPremultipliedAlpha(true);

    if (this.nativeRig) {
      this.getModel().update();
      const native = !is08 ? "04" : mocFile === "Kurisu08-Classic.moc3" ? "jacket" : mocFile === "Kurisu08-Holly.moc3" ? "holly" : "coat";
      this.wardrobe = new Wardrobe(this.gl, renderer, this.getModel(), native);
    }
    await this.motions.load(this.settings, directory, signal);
    signal.throwIfAborted();
    this.ready = true;
  }

  private async highResolutionTexture(directory: string, file: string, signal: AbortSignal) {
    if (this.gl.getParameter(this.gl.MAX_TEXTURE_SIZE) >= 8192) {
      try {
        return await loadTexture(this.gl, directory + "8k/" + file, signal, 8192);
      } catch (error) {
        signal.throwIfAborted();
        if (this.gl.isContextLost()) throw error;
        console.warn("8K texture unavailable. Using the bundled 4K texture.", error);
      }
    }
    return loadTexture(this.gl, directory + file, signal);
  }

  private async fetchBuffer(path: string): Promise<ArrayBuffer> {
    const response = await fetch(path, { signal: this.loading.signal });
    if (!response.ok) throw new Error(`Failed to load ${path}: ${response.status}`);
    return response.arrayBuffer();
  }

  playMotion(group: string, index = 0, force = false, background = false): PlayMotionResult {
    return this.ready ? this.motions.playMotion(group, index, force, background) : "not-ready";
  }

  setSpeaking(speaking: boolean): void {
    if (this.speaking === speaking) return;
    this.speaking = speaking;
    this.motions.setSpeaking(speaking);

    if (!speaking) {
      this.lipSyncValue = 0;
      if (this.ready && this.mouthOpenIndex >= 0) this.getModel().setParameterValueByIndex(this.mouthOpenIndex, 0);
    }
  }

  setLipSyncValue(value: number): void {
    this.lipSyncValue = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  }

  get motionPriority(): number {
    return this.motions.priority;
  }

  resetMotion(): void {
    if (!this.ready) return;
    const model = this.getModel();
    const count = model.getParameterCount();
    for (let index = 0; index < count; index++) {
      model.setParameterValueByIndex(index, model.getParameterDefaultValue(index));
    }
    model.saveParameters();
    this.motions.reset();
  }

  parameterIds(): readonly string[] {
    return this.ready ? realParameterIds(this.getModel()) : [];
  }

  update(deltaSeconds: number, overlay?: ParameterOverlay): void {
    if (!this.ready) return;
    const model = this.getModel();
    model.loadParameters();
    const priority = this.motions.update(model, deltaSeconds);
    // The 04 idle only keys breath. Restore neutral between samples so a
    // finished reaction never leaves residual head, hand or eyelid values.
    if (!this.nativeRig) model.saveParameters();
    this.pose = overlay?.(model, priority, deltaSeconds) || undefined;
    if (this.speaking && this.mouthOpenIndex >= 0 && this.mouthOpenIndex < model.getParameterCount()) {
      model.setParameterValueByIndex(this.mouthOpenIndex, this.lipSyncValue);
    }
    if (this.nativeRig) {
      this._physics.evaluate(model, deltaSeconds);
      // The native rig writes the loose hair and tie at full weight.
      this.afterPhysics?.(model);
    }
    model.update();
  }

  draw(matrix: CubismMatrix44, viewport: number[]): void {
    if (!this.ready) return;
    const finalMatrix = this.finalMatrix;
    finalMatrix.setMatrix(matrix.getArray());
    finalMatrix.multiplyByMatrix(this.getModelMatrix());
    const renderer = this.getRenderer();
    this.wardrobe?.prepare();
    renderer.setMvpMatrix(finalMatrix);
    // WebGL uses null for the canvas framebuffer; the SDK declaration omits it.
    renderer.setRenderState(null!, viewport);
    const render = () => renderer.drawModel("/cubism-shaders/WebGL/");
    if (this.mesh) this.mesh.draw(this.pose, render);
    else render();
  }

  override release(): void {
    if (this.released) return;
    this.released = true;
    this.ready = false;
    this.speaking = false;
    this.lipSyncValue = 0;
    this.mesh = this.pose = undefined;
    this.loading.abort();
    this.wardrobe?.release();
    this.wardrobe = undefined;
    this.motions.release();
    super.release();
    for (const texture of this.textures) this.gl.deleteTexture(texture);
    this.textures.length = 0;
    this.settings?.release();
    this.settings = null;
  }
}
