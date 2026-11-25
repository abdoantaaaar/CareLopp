import type { AssistantStatus } from '../types';

export const SKETCHFAB_ORB_MODEL_ID = 'd4f0692c13d748c78426be370c734df8';
export const SKETCHFAB_VIEWER_SDK = 'https://static.sketchfab.com/api/sketchfab-viewer-1.12.1.js';
export const SKETCHFAB_ORB_URL = `https://sketchfab.com/3d-models/wavy-lines-effect-${SKETCHFAB_ORB_MODEL_ID}`;
export const SKETCHFAB_ORB_BACKGROUND = '#FFFFFF';

export type SketchfabAnimation = [uid: string, name: string, duration: number];
type Callback = (error?: unknown) => void;
export interface SketchfabMaterial {
  stateSetID: number;
  channels: Record<string, unknown> & {
    Opacity?: { type?: string; enable?: boolean; [key: string]: unknown };
  };
  [key: string]: unknown;
}
export interface SketchfabViewerApi {
  start(callback?: () => void): void;
  stop(callback?: () => void): void;
  addEventListener(event: 'viewerready', callback: () => void): void;
  getAnimations(callback: (error: unknown, animations?: SketchfabAnimation[]) => void): void;
  setCurrentAnimationByUID(uid: string, callback: Callback): void;
  setCycleMode(mode: 'loopOne', callback: Callback): void;
  setSpeed(speed: number, callback: Callback): void;
  play(callback?: Callback): void;
  pause(callback?: Callback): void;
  setUserInteraction(enabled: boolean, callback?: Callback): void;
  setBackground(options: { color: number[] }, callback?: () => void): void;
  getMaterialList(callback: (error: unknown, materials?: SketchfabMaterial[]) => void): void;
  setMaterial(material: SketchfabMaterial, callback: () => void): void;
}

export type OrbViewerStatus = 'loading' | 'ready' | 'failed';
export type OrbViewerFailure = 'sdk_load' | 'viewer_init' | 'load_timeout' | 'animation_missing' | 'animation_control' | 'material_setup';
export interface OrbViewerNotice {
  status: OrbViewerStatus;
  failure?: OrbViewerFailure;
  animationCount?: number;
  animation?: SketchfabAnimation;
}

export const ORB_ANIMATION_SPEEDS: Record<AssistantStatus, number> = {
  idle: 0.65,
  listening: 0,
  processing: 1,
  speaking: 1.3,
  error: 0.2,
  success: 0.65,
};

/** Contains only presentation state. Never receives identity, audio, or clinical data. */
export class SketchfabOrbController {
  private disposed = false;
  private ready = false;
  private initializing = false;
  private state: AssistantStatus = 'idle';
  private reducedMotion = false;
  private visible = true;
  private revision = 0;

  constructor(private readonly api: SketchfabViewerApi, private readonly onNotice: (notice: OrbViewerNotice) => void) {}

  start() {
    this.guard(() => this.api.addEventListener('viewerready', () => this.guard(() => {
      if (this.ready || this.initializing) return;
      this.initializing = true;
      this.api.setUserInteraction(false);
      // Opaque background; no paid transparency or hidden branding options.
      this.api.setBackground({ color: [1, 1, 1] });
      this.prepareWhiteBackground(() => this.api.getAnimations((error, animations) => this.guard(() => {
        const animation = animations?.find((item) => typeof item[0] === 'string' && item[0] && Number.isFinite(item[2]) && item[2] > 0);
        if (error || !animation) { this.fail('animation_missing'); return; }
        this.api.setCurrentAnimationByUID(animation[0], (selectionError) => this.guard(() => {
          if (selectionError) { this.fail('animation_control'); return; }
          this.api.setCycleMode('loopOne', (cycleError) => this.guard(() => {
            if (cycleError) { this.fail('animation_control'); return; }
            this.ready = true;
            this.onNotice({ status: 'ready', animationCount: animations?.length, animation });
            this.apply();
          }));
        }));
      })));
    })));
    this.guard(() => this.api.start());
  }

  private prepareWhiteBackground(done: () => void) {
    this.api.getMaterialList((error, materials) => this.guard(() => {
      if (error || !Array.isArray(materials)) { this.fail('material_setup'); return; }
      // This model uses additive light, which disappears against white. Change only
      // the local viewer's blending mode, retaining its original textures/animation.
      // setMaterial is presentation-only; it does not save changes to Sketchfab.
      const additive = materials.filter((material) => material.channels?.Opacity?.type === 'additive');
      let pending = additive.length;
      if (!pending) { done(); return; }
      for (const material of additive) {
        this.api.setMaterial({
          ...material,
          channels: { ...material.channels, Opacity: { ...material.channels.Opacity, type: 'alphaBlend' } },
        }, () => this.guard(() => { if (--pending === 0) done(); }));
      }
    }));
  }

  update(state: AssistantStatus, reducedMotion = false, visible = true) {
    if (this.disposed) return;
    // Runtime allowlist also protects future callers/bridges.
    if (!Object.hasOwn(ORB_ANIMATION_SPEEDS, state)) return;
    this.state = state;
    this.reducedMotion = reducedMotion;
    this.visible = visible;
    this.apply();
  }

  private apply() {
    if (!this.ready || this.disposed) return;
    const revision = ++this.revision;
    if (this.state === 'listening' || this.reducedMotion || !this.visible) { this.guard(() => this.api.pause()); return; }
    this.guard(() => this.api.setSpeed(ORB_ANIMATION_SPEEDS[this.state], (error) => this.guard(() => {
      if (this.disposed || revision !== this.revision) return;
      if (error) { this.fail('animation_control'); return; }
      this.api.play((playError) => {
        if (!this.disposed && revision === this.revision && playError) this.fail('animation_control');
      });
    })));
  }

  private guard(action: () => void) {
    if (this.disposed) return;
    try { action(); } catch { this.fail('animation_control'); }
  }

  private fail(failure: OrbViewerFailure) {
    if (this.disposed) return;
    this.onNotice({ status: 'failed', failure });
    this.dispose();
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    ++this.revision;
    try { this.api.pause(); } catch { /* Detached viewer cannot affect the voice call. */ }
    try { this.api.stop(); } catch { /* The iframe is unloaded by its owner as well. */ }
  }
}
