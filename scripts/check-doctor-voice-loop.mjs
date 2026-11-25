// Execute the actual component's hooks with injected audio/clock/socket ports.
// This is a mocked lifecycle regression, not a browser/device microphone test.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const moduleUrl = (code) => `data:text/javascript;base64,${Buffer.from(code).toString('base64')}`;
const compile = (path) => ts.transpileModule(readFileSync(new URL(`../${path}`, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const hooks = [], effects = [], timers = new Map();
let cursor = 0, pending = true, tree, now = 100, timerId = 0;
const same = (a, b) => a && b && a.length === b.length && a.every((item, i) => Object.is(item, b[i]));
const h = {
  useState(initial) {
    const i = cursor++;
    hooks[i] ??= { value: typeof initial === 'function' ? initial() : initial };
    return [hooks[i].value, (value) => {
      const next = typeof value === 'function' ? value(hooks[i].value) : value;
      if (!Object.is(next, hooks[i].value)) { hooks[i].value = next; pending = true; }
    }];
  },
  useRef(value) { const i = cursor++; return hooks[i] ??= { current: value }; },
  useCallback(callback, deps) {
    const i = cursor++;
    if (!same(hooks[i]?.deps, deps)) hooks[i] = { callback, deps };
    return hooks[i].callback;
  },
  useEffect(effect, deps) {
    const i = cursor++;
    if (same(hooks[i]?.deps, deps)) return;
    const old = hooks[i]; hooks[i] = { deps, cleanup: old?.cleanup };
    effects.push(() => { hooks[i].cleanup?.(); hooks[i].cleanup = effect(); });
  },
  setTimeout(callback, ms) { const id = ++timerId; timers.set(id, { callback, at: now + ms }); return id; },
  clearTimeout(id) { timers.delete(id); },
  recorderState: { isRecording: false, durationMillis: 0, metering: -70 },
  playerStatus: { playing: false, didJustFinish: false },
  sent: 0, recordingStarts: 0, playCalls: 0,
};
h.recorder = {
  uri: 'blob:synthetic-recording', prepareToRecordAsync: async () => {},
  record() { h.recordingStarts++; h.recorderState = { isRecording: true, durationMillis: 0, metering: -70 }; pending = true; },
  async stop() { h.recorderState = { ...h.recorderState, isRecording: false }; pending = true; },
};
const listeners = new Set();
h.player = {
  pause() { h.playerStatus = { playing: false }; pending = true; },
  replace() {}, play() { h.playCalls++; h.playerStatus = { playing: true }; pending = true; },
  addListener(_name, callback) { listeners.add(callback); return { remove: () => listeners.delete(callback) }; },
};
class Socket {
  constructor(handlers) { this.handlers = handlers; h.socket = this; }
  async connect() { this.handlers.onEvent({ type: 'session_ready' }); }
  async response() {
    this.handlers.onEvent({ type: 'assistant_response' });
    await this.handlers.onAudio('synthetic', { uri: 'blob:synthetic-reply', cleanup: async () => {} });
  }
  startCall() { void this.response(); }
  async sendRecording() { h.sent++; await this.response(); }
  selectPatient() { return false; }
  close() {} replayReply() {}
}
h.Socket = Socket;
globalThis.__doctorVoiceTest = h;
const stub = (exports) => moduleUrl(`const h=globalThis.__doctorVoiceTest; ${exports}`);
const modules = {
  react: stub('export const {useState,useRef,useCallback,useEffect}=h;'),
  'react/jsx-runtime': stub('export const jsx=(type,props)=>({type,props}); export const jsxs=jsx;'),
  'react-native': stub("export const View='View',Pressable='Pressable',ActivityIndicator='ActivityIndicator'; export const StyleSheet={create:x=>x};"),
  'expo-audio': stub(`export const requestRecordingPermissionsAsync=async()=>({granted:true}),setAudioModeAsync=async()=>{},useAudioRecorder=()=>h.recorder,useAudioRecorderState=()=>h.recorderState,useAudioPlayer=()=>h.player,useAudioPlayerStatus=()=>h.playerStatus;`),
  '@/services/api-client': stub("export const authTokenStore={get:async()=>'synthetic-token'};"),
  '@/services/temporary-audio': stub('export const deleteTemporaryAudio=async()=>{};'),
  '@/services/doctor-assistant-voice-socket': stub('export const DoctorAssistantVoiceSocket=h.Socket;'),
  '@/services/voice-call-state': moduleUrl(compile('src/services/voice-call-state.ts')),
  '@/services/voice-recording-options': stub('export const VOICE_RECORDING_OPTIONS={};'),
  '@/theme': stub('export const colors={},radii={},spacing={};'),
  './ui/app-text': stub("export const AppText='AppText';"),
  './careloop-voice-orb': stub("export const CareLoopVoiceOrb='CareLoopVoiceOrb';"),
  './ui/careloop-orb-stage': stub("export const CareLoopOrbStage='CareLoopOrbStage';"),
};
let code = compile('src/components/doctor-voice-call.tsx');
code = 'const {setTimeout,clearTimeout}=globalThis.__doctorVoiceTest;\n' + code.replace(/from (["'])([^"']+)\1/g, (_match, _quote, specifier) => {
  assert.ok(modules[specifier], `Unexpected dependency ${specifier}`);
  return `from '${modules[specifier]}'`;
});
const { DoctorVoiceCall } = await import(moduleUrl(code));
async function settle() {
  for (let i = 0; i < 25; i++) {
    await Promise.resolve();
    if (pending) {
      pending = false; cursor = 0; tree = DoctorVoiceCall({});
      while (effects.length) effects.shift()();
    }
  }
}
async function advance(ms) {
  now += ms;
  const due = [...timers].filter(([, timer]) => timer.at <= now);
  for (const [id, timer] of due) { timers.delete(id); timer.callback(); }
  await settle();
}
function findPressable(node) {
  if (!node || typeof node !== 'object') return null;
  if (node.type === 'Pressable' && typeof node.props?.onPress === 'function') return node;
  const children = node.props?.children;
  for (const child of Array.isArray(children) ? children : [children]) {
    const found = findPressable(child);
    if (found) return found;
  }
  return null;
}
function status(event) { h.playerStatus = event; for (const listener of listeners) listener(event); pending = true; }
async function finishPlayback() {
  // Native can clear didJustFinish before the next React render.
  status({ playing: false, didJustFinish: true });
  status({ playing: false, didJustFinish: false });
  await settle(); await advance(251);
}
async function sample(level, ms = 120) {
  now += ms;
  h.recorderState = { ...h.recorderState, durationMillis: h.recorderState.durationMillis + ms, metering: level };
  pending = true; await settle();
}
const realNow = Date.now;
Date.now = () => now;
try {
  await settle();
  findPressable(tree)?.props.onPress(); await settle();
  assert.equal(h.playCalls, 1, 'Opening audio plays');
  await finishPlayback();
  assert.equal(h.recordingStarts, 1, 'Ephemeral finish event resumes the microphone');
  for (let turn = 1; turn <= 2; turn++) {
    await sample(-20); await sample(-20); await sample(-20);
    for (let i = 0; i < 12; i++) await sample(-70);
    assert.equal(h.sent, turn, 'Constant silence still submits exactly one recorded turn');
    assert.equal(h.playCalls, turn + 1, 'Each reply plays');
    await finishPlayback();
    assert.equal(h.recordingStarts, turn + 1, 'Each reply resumes listening');
  }
  await h.socket.response();
  status({ playing: false, isLoaded: false, isBuffering: true });
  await settle(); await advance(4500);
  assert.equal(JSON.stringify(tree).includes('تحميل الصوت اتأخر'), false, 'Buffering audio is not failed after four seconds');
  status({ playing: true, isLoaded: true, isBuffering: false });
  await settle(); await advance(12000);
  assert.equal(JSON.stringify(tree).includes('تحميل الصوت اتأخر'), false, 'Playback cancels the loading deadline');
  findPressable(tree)?.props.onPress(); await settle(); await advance(5000);
  assert.equal(h.recorderState.isRecording, false, 'End call stops recording');
  assert.equal(h.sent, 2, 'End call cannot send another turn');
  console.log('DOCTOR_TWO_TURNS_CONSTANT_SILENCE_AND_TRANSIENT_PLAYBACK_END=PASS');
} finally {
  Date.now = realNow;
  for (const hook of hooks) hook?.cleanup?.();
  delete globalThis.__doctorVoiceTest;
}
