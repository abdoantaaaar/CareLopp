import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const compile = (path) => ts.transpileModule(read(path), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const asModule = (text) => `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const controllerUrl = asModule(compile('src/services/sketchfab-orb-controller.ts'));
const { SketchfabOrbController, SKETCHFAB_ORB_MODEL_ID } = await import(controllerUrl);
assert.equal(SKETCHFAB_ORB_MODEL_ID, 'd4f0692c13d748c78426be370c734df8');

function fixture(options = {}) {
  const calls = [], notices = [];
  let ready, animationsCallback;
  const speedCallbacks = [];
  const api = {
    start: () => calls.push(['start']), stop: () => calls.push(['stop']),
    addEventListener: (event, callback) => { assert.equal(event, 'viewerready'); ready = callback; },
    getAnimations: (callback) => { animationsCallback = callback; if (!options.deferAnimations) callback(null, options.animations ?? [['public-animation', 'Animation', 20]]); },
    setCurrentAnimationByUID: (id, callback) => { calls.push(['select', id]); callback(null); },
    setCycleMode: (mode, callback) => { calls.push(['loop', mode]); callback(null); },
    setSpeed: (speed, callback) => { calls.push(['speed', speed]); if (options.throwSpeed) throw new Error('synthetic viewer failure'); if (options.deferSpeed) speedCallbacks.push(callback); else callback(null); },
    play: (callback) => { calls.push(['play']); callback?.(null); },
    pause: () => calls.push(['pause']),
    setUserInteraction: (enabled) => calls.push(['interaction', enabled]),
    setBackground: (value) => calls.push(['background', value]),
    getMaterialList: (callback) => callback(options.materialError ? new Error('synthetic') : null, options.materials ?? [{ stateSetID: 7, channels: { Opacity: { type: 'additive', enable: true, texture: { uid: 'original' } } } }]),
    setMaterial: (material, callback) => { calls.push(['material', material]); callback(); },
  };
  const controller = new SketchfabOrbController(api, (notice) => notices.push(notice));
  controller.start();
  return { controller, calls, notices, speedCallbacks, ready: () => ready(), animations: (value) => animationsCallback(null, value) };
}

const main = fixture();
main.controller.update('listening');
assert.equal(main.calls.some(([name]) => name === 'speed'), false, 'Wait for viewerready');
main.ready();
assert.deepEqual(main.calls.find(([name]) => name === 'background')[1], { color: [1, 1, 1] }, 'Opaque white model background matches the page');
assert.ok(main.calls.some(([name, mode]) => name === 'loop' && mode === 'loopOne'));
assert.equal(main.notices[0].animationCount, 1);
assert.equal(main.calls.at(-1)[0], 'pause', 'Listening pauses the real model animation');
const material = main.calls.find(([name]) => name === 'material')[1];
assert.equal(material.stateSetID, 7);
assert.equal(material.channels.Opacity.type, 'alphaBlend', 'Additive glow must not disappear on white');
assert.deepEqual(material.channels.Opacity.texture, { uid: 'original' }, 'Original opacity texture is preserved');
for (const [state, speed] of [['idle', 0.65], ['processing', 1], ['speaking', 1.3], ['error', 0.2]]) {
  main.controller.update(state);
  assert.equal(main.calls.filter(([name]) => name === 'speed').at(-1)[1], speed);
}
main.controller.update('listening');
assert.equal(main.calls.at(-1)[0], 'pause');
assert.equal(main.calls.filter(([name]) => name === 'start').length, 1, 'State changes do not reinitialize');
assert.equal(main.calls.filter(([name]) => name === 'select').length, 1);
let playCount = main.calls.filter(([name]) => name === 'play').length;
main.controller.update('speaking', true);
main.controller.update('listening', false, false);
assert.equal(main.calls.filter(([name]) => name === 'play').length, playCount, 'Reduced motion and hidden page pause');
const count = main.calls.length;
main.controller.update('unsupported-command');
assert.equal(main.calls.length, count, 'Only supported visual states are accepted');
main.controller.dispose(); main.controller.dispose(); main.controller.update('speaking');
assert.equal(main.calls.filter(([name]) => name === 'stop').length, 1, 'Idempotent disposal');

const missing = fixture({ animations: [] }); missing.ready();
assert.equal(missing.notices.at(-1).failure, 'animation_missing');
const badMaterial = fixture({ materialError: true }); badMaterial.ready();
assert.equal(badMaterial.notices.at(-1).failure, 'material_setup');
const unchanged = fixture({ materials: [{ stateSetID: 8, channels: { Opacity: { type: 'alphaBlend' } } }] }); unchanged.ready();
assert.equal(unchanged.calls.some(([name]) => name === 'material'), false, 'Non-additive materials are not rewritten');
assert.equal(unchanged.notices.at(-1).status, 'ready');
unchanged.controller.dispose();
const failed = fixture({ throwSpeed: true }); failed.ready();
assert.equal(failed.notices.at(-1).failure, 'animation_control');
const late = fixture({ deferAnimations: true }); late.ready(); late.controller.dispose(); late.animations([['a', 'Late', 2]]);
assert.equal(late.notices.length, 0, 'Late callbacks cannot revive disposed viewers');
const racing = fixture({ deferSpeed: true }); racing.ready(); racing.controller.update('listening', true); racing.speedCallbacks[0](null);
assert.equal(racing.calls.some(([name]) => name === 'play'), false, 'Old callbacks cannot resume a paused viewer');
racing.controller.dispose();

// Exercise the actual SDK loader against a fake DOM, without network access.
const scripts = [];
globalThis.window = {};
globalThis.document = {
  createElement: () => ({ remove() { this.removed = true; } }),
  head: { appendChild(script) { scripts.push(script); } },
};
const loaderCode = compile('src/services/sketchfab-viewer.web.ts').replace('./sketchfab-orb-controller', controllerUrl);
const { loadSketchfabViewer, SKETCHFAB_ORB_OPTIONS } = await import(asModule(loaderCode));
assert.equal(SKETCHFAB_ORB_OPTIONS.ui_controls, 0);
assert.equal(SKETCHFAB_ORB_OPTIONS.ui_animations, 0);
assert.equal(SKETCHFAB_ORB_OPTIONS.ui_stop, 0);
assert.equal(SKETCHFAB_ORB_OPTIONS.ui_watermark, 0, 'Request official hiding; Sketchfab still enforces account eligibility');
const one = loadSketchfabViewer(), two = loadSketchfabViewer();
assert.equal(one, two); assert.equal(scripts.length, 1);
assert.equal(scripts[0].referrerPolicy, 'no-referrer');
assert.equal(scripts[0].src, 'https://static.sketchfab.com/api/sketchfab-viewer-1.12.1.js');
scripts[0].onerror();
await assert.rejects(one, /sketchfab_sdk_unavailable/);
const retry = loadSketchfabViewer();
window.Sketchfab = class PublicSdk {};
scripts[1].onload();
assert.equal(await retry, window.Sketchfab);
delete globalThis.window; delete globalThis.document;

console.log('LEGACY_SKETCHFAB_CONTROLLER_AND_LOADER=PASS (not used by active UI)');
await import('./check-voice-orb.mjs');
