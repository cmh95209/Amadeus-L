import type { AvatarBackend, PulseResult, ResolvedCue, ResolvedState, ResetReason } from "../avatar/backend";
import type { Rating } from "../avatar/contract";
import { Live2DBackend } from "../live2d/Live2DBackend";
import { Kurisu04Backend, type Stage } from "./Kurisu04Backend";
import type { Mode } from "./view";

// A fresh canvas owns each renderer. The director and the voice player survive changes.
export class AvatarSwitch implements AvatarBackend<Stage> {
  private renderer: Live2DBackend | Kurisu04Backend;
  private level?: number;

  constructor(mode: Mode) { this.renderer = this.create(mode); }

  private create(mode: Mode) {
    return mode === "classic" ? new Live2DBackend() : new Kurisu04Backend(mode);
  }

  choose(mode: Mode) {
    this.renderer.destroy();
    this.renderer = this.create(mode);
    this.renderer.setSpeechLevel(this.level);
  }

  init(stage: Stage) { return this.renderer.init(stage); }
  capabilities() { return this.renderer.capabilities(); }
  setSpeechLevel(level?: number) { this.level = level; this.renderer.setSpeechLevel(level); }
  apply(state: ResolvedState, dt: number) { this.renderer.apply(state, dt); }
  playReaction(cues: readonly ResolvedCue[], rating: Rating): PulseResult {
    return this.renderer.playReaction(cues, rating);
  }
  reset(epoch: number, reason: ResetReason) { this.renderer.reset(epoch, reason); }
  isContextLost() { return this.renderer.isContextLost(); }
  destroy() { this.renderer.destroy(); }
}
