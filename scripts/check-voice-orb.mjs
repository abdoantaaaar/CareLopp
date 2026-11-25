import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const compile = (path) => ts.transpileModule(read(path), { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const moduleUrl = (source) => `data:text/javascript;base64,${Buffer.from(source).toString('base64')}`;
const geometryUrl = moduleUrl(compile('src/services/voice-orb-geometry.ts'));
const { createVoiceOrbFrame, advanceVoiceOrb } = await import(geometryUrl);
const first = createVoiceOrbFrame(0);
assert.equal(first.length, 96);
assert.equal(new Set(first.map(face => face.id)).size, 96);
assert.deepEqual(createVoiceOrbFrame(0), first, 'The first visible frame requires no async assets');
for (const phase of [0, 0.5, 1.5, 3, 5.5, NaN]) {
  const faces = createVoiceOrbFrame(phase);
  for (let i = 0; i < faces.length; i++) {
    assert.ok(Number.isFinite(faces[i].depth));
    assert.doesNotMatch(faces[i].path, /NaN|Infinity/);
    const coordinates = faces[i].path.match(/-?\d+(?:\.\d+)?/g).map(Number);
    assert.ok(coordinates.every(value => value > 0 && value < 260), 'Every perspective stays inside the viewBox');
    if (i) assert.ok(faces[i].depth >= faces[i - 1].depth, 'Back surfaces render first');
  }
}
assert.notDeepEqual(createVoiceOrbFrame(0.5), first, 'Rotation changes projected geometry');
assert.equal(advanceVoiceOrb(1, 100, 'listening'), 1);
assert.ok(advanceVoiceOrb(1, 100, 'speaking') > advanceVoiceOrb(1, 100, 'processing'));
assert.ok(advanceVoiceOrb(1, 100, 'processing') > advanceVoiceOrb(1, 100, 'idle'));
assert.equal(advanceVoiceOrb(1, 60000, 'idle'), advanceVoiceOrb(1, 100, 'idle'), 'Resuming from background does not jump');
assert.equal(advanceVoiceOrb(1, -100, 'idle'), 1);

// SSR of the actual component with platform drawing ports, not a copied visual.
const require = createRequire(import.meta.url);
const reactUrl = pathToFileURL(require.resolve('react')).href;
const native = moduleUrl(`import {createElement} from '${reactUrl}';export const AppState={currentState:'active'};export const AccessibilityInfo={};export const StyleSheet={create:x=>x};export const View=({children,style,testID,pointerEvents,accessibilityLabel})=>createElement('div',{'data-testid':testID,'aria-label':accessibilityLabel,style:{...Object.assign({},...style),pointerEvents}},children);`);
const svg = moduleUrl(`import {createElement} from '${reactUrl}';export default function Svg({accessible,...props}){return createElement('svg',props)};export const Defs='defs',Ellipse='ellipse',Path='path',RadialGradient='radialGradient',Stop='stop';`);
const imports = { react: reactUrl, 'react/jsx-runtime': pathToFileURL(require.resolve('react/jsx-runtime')).href, 'react-native': native, 'react-native-svg': svg, '@/services/voice-orb-geometry': geometryUrl };
const component = compile('src/components/careloop-voice-orb.tsx').replace(/from (["'])([^"']+)\1/g, (_match, _quote, name) => {
  assert.ok(imports[name], `Unexpected orb dependency: ${name}`);
  return `from '${imports[name]}'`;
});
const { CareLoopVoiceOrb } = await import(moduleUrl(component));
const markup = renderToStaticMarkup(createElement(CareLoopVoiceOrb, { state: 'idle' }));
assert.equal((markup.match(/<path /g) ?? []).length, 96);
assert.match(markup, /careloop-local-orb/);
assert.match(markup, /pointer-events:none/);
assert.doesNotMatch(markup, /iframe|https?:|Loading|جاري تحميل|Sketchfab|<a |<button/i);
for (const path of ['src/app/index.tsx', 'src/components/doctor-voice-call.tsx', 'src/app/patient/onboarding/conversation.tsx']) {
  assert.match(read(path), /<CareLoopVoiceOrb/);
  assert.doesNotMatch(read(path), /<AIOrb|<CareLoopSketchfabOrb/);
}
console.log('LOCAL_ORB_IMMEDIATE_RENDER_GEOMETRY_VOICE_STATES_NO_NETWORK_OR_BRANDING=PASS');
