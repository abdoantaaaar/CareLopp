import { SKETCHFAB_VIEWER_SDK, type SketchfabViewerApi } from './sketchfab-orb-controller';

interface SketchfabOptions {
  success: (api: SketchfabViewerApi) => void;
  error: () => void;
  autostart: 1;
  animation_autoplay: 0;
  camera: 0;
  scrollwheel: 0;
  dnt: 1;
  ui_stop: 0;
  ui_controls: 0;
  ui_animations: 0;
  ui_infos: 0;
  ui_hint: 0;
  ui_watermark: 0;
}
export type SketchfabConstructor = new (version: string, iframe: HTMLIFrameElement) => { init(modelId: string, options: SketchfabOptions): void };

// Official options only. Sketchfab enforces the model owner's account entitlements.
export const SKETCHFAB_ORB_OPTIONS = {
  autostart: 1, animation_autoplay: 0, camera: 0, scrollwheel: 0, dnt: 1,
  ui_stop: 0, ui_controls: 0, ui_animations: 0, ui_infos: 0, ui_hint: 0, ui_watermark: 0,
} as const;
declare global { interface Window { Sketchfab?: SketchfabConstructor } }

let pendingSdk: Promise<SketchfabConstructor> | null = null;

/** Load only the official SDK, once; no model assets are downloaded into the project. */
export function loadSketchfabViewer(): Promise<SketchfabConstructor> {
  if (window.Sketchfab) return Promise.resolve(window.Sketchfab);
  if (pendingSdk) return pendingSdk;
  pendingSdk = new Promise<SketchfabConstructor>((resolve, reject) => {
    const script = document.createElement('script');
    script.src = SKETCHFAB_VIEWER_SDK;
    script.async = true;
    script.referrerPolicy = 'no-referrer';
    const finish = (success: boolean) => {
      clearTimeout(timeout);
      script.onload = null;
      script.onerror = null;
      if (success && window.Sketchfab) resolve(window.Sketchfab);
      else { script.remove(); pendingSdk = null; reject(new Error('sketchfab_sdk_unavailable')); }
    };
    const timeout = setTimeout(() => finish(false), 12_000);
    script.onload = () => finish(true);
    script.onerror = () => finish(false);
    document.head.appendChild(script);
  });
  return pendingSdk;
}
