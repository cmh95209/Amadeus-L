import { CubismModelSettingJson } from "@framework/cubismmodelsettingjson";
import { CubismFramework } from "@framework/live2dcubismframework";
import { CubismMatrix44 } from "@framework/math/cubismmatrix44";
import { CubismUserModel } from "@framework/model/cubismusermodel";
import type { CubismIdHandle } from "@framework/id/cubismid";
import type { CubismModel } from "@framework/model/cubismmodel";
import { MotionPlayer } from "./MotionPlayer";
import type { PlayMotionResult } from "./MotionPlayer";
import { loadTexture } from "./textureLoader";

export type ParameterOverlay = (model: CubismModel, motionPriority: number, dt: number) => void;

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
  private readonly loading = new AbortController();
  private readonly textures: WebGLTexture[] = [];
  private readonly finalMatrix = new CubismMatrix44();
  private released = false;
  private ready = false;
  private speaking = false;
  private lipSyncValue = 0;
  private mouthOpenIndex = -1;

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
    this.mouthOpenIndex = findRealParameterIndex(this.getModel(), CubismFramework.getIdManager().getId("ParamMouthOpenY"));
    // Seed the pose restored by the first animation frame.
    this.getModel().saveParameters();

    this.createRenderer(this.gl.canvas.width, this.gl.canvas.height);
    const renderer = this.getRenderer();
    renderer.startUp(this.gl);
    for (let index = 0; index < this.settings.getTextureCount(); index++) {
      const file = this.settings.getTextureFileName(index);
      if (!file) continue;
      const texture = await loadTexture(this.gl, directory + file, signal);
      if (signal.aborted) {
        this.gl.deleteTexture(texture);
        signal.throwIfAborted();
      }
      this.textures.push(texture);
      renderer.bindTexture(index, texture);
    }
    renderer.setIsPremultipliedAlpha(true);

    await this.motions.load(this.settings, directory, signal);
    signal.throwIfAborted();
    this.ready = true;
  }

  private async fetchBuffer(path: string): Promise<ArrayBuffer> {
    const response = await fetch(path, { signal: this.loading.signal });
    if (!response.ok) throw new Error(`Failed to load ${path}: ${response.status}`);
    return response.arrayBuffer();
  }

  playMotion(group: string): PlayMotionResult {
    return this.ready ? this.motions.playMotion(group) : "not-ready";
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
    // Keep overlays and lip-sync out of the next motion frame.
    model.saveParameters();
    overlay?.(model, priority, deltaSeconds);
    if (this.speaking && this.mouthOpenIndex >= 0 && this.mouthOpenIndex < model.getParameterCount()) {
      model.setParameterValueByIndex(this.mouthOpenIndex, this.lipSyncValue);
    }
    model.update();
  }

  draw(matrix: CubismMatrix44, viewport: number[]): void {
    if (!this.ready) return;
    const finalMatrix = this.finalMatrix;
    finalMatrix.setMatrix(matrix.getArray());
    finalMatrix.multiplyByMatrix(this.getModelMatrix());
    const renderer = this.getRenderer();
    renderer.setMvpMatrix(finalMatrix);
    // WebGL uses null for the canvas framebuffer; the SDK declaration omits it.
    renderer.setRenderState(null!, viewport);
    renderer.drawModel("/cubism-shaders/WebGL/");
  }

  override release(): void {
    if (this.released) return;
    this.released = true;
    this.ready = false;
    this.speaking = false;
    this.lipSyncValue = 0;
    this.loading.abort();
    this.motions.release();
    super.release();
    for (const texture of this.textures) this.gl.deleteTexture(texture);
    this.textures.length = 0;
    this.settings?.release();
    this.settings = null;
  }
}
