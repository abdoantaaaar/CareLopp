import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const url = (text) => `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const source = readFileSync(new URL('../src/services/doctor-assistant-voice-socket.ts', import.meta.url), 'utf8');
const api = url("export const apiBaseUrl='http://test.invalid',apiClient={issueDoctorAssistantVoiceTicket:async()=>({ticket:'synthetic',websocket_path:'/voice'})};");
const audio = url('export const readVoiceRecording=async()=>({bytes:new Uint8Array([1]),extension:"mp3",contentType:"audio/mpeg"}); export const createPlayableVoiceAudio=async()=>({uri:"blob:synthetic",cleanup:async()=>{}});');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 } }).outputText
  .replace("'@/services/api-client'", `'${api}'`).replace("'@/services/voice-audio-file'", `'${audio}'`);
const { DoctorAssistantVoiceSocket } = await import(url(code));
const original = globalThis.WebSocket;
let transport;
class FakeWebSocket {
  static OPEN = 1;
  readyState = 1;
  bufferedAmount = 0;
  constructor() { transport = this; queueMicrotask(() => this.onopen()); }
  send(data) {
    if (typeof data === 'string' && JSON.parse(data).type === 'authenticate') this.emit({ type: 'session_ready' });
  }
  emit(data) { this.onmessage({ data: typeof data === 'object' && !(data instanceof ArrayBuffer) ? JSON.stringify(data) : data }); }
  close() { this.readyState = 3; this.onclose({ reason: '' }); }
}
globalThis.WebSocket = FakeWebSocket;
const events = [];
let disconnects = 0, playbackAttempts = 0;
const socket = new DoctorAssistantVoiceSocket({
  onEvent: (event) => events.push(event), onDisconnect: () => disconnects++,
  onAudio: async () => { playbackAttempts++; if (playbackAttempts === 1) throw new Error('Synthetic playback failure'); },
});
async function settle() { for (let i = 0; i < 25; i++) await Promise.resolve(); }
function reply() {
  transport.emit({ type: 'assistant_audio_start', turn_id: 'synthetic-turn' });
  transport.emit(new Uint8Array([1, 2, 3]).buffer);
  transport.emit({ type: 'assistant_audio_end', turn_id: 'synthetic-turn' });
}
try {
  await socket.connect('synthetic-token');
  reply(); await settle();
  assert.equal(disconnects, 0);
  assert.ok(events.some((event) => event.code === 'audio_playback_unavailable'));
  reply(); await settle();
  assert.equal(playbackAttempts, 2, 'The same socket can play the next reply');
  socket.close();
  reply(); await settle();
  assert.equal(playbackAttempts, 2, 'Closed sessions ignore queued audio');
  assert.equal(disconnects, 0, 'Intentional close is not a provider failure');
  console.log('DOCTOR_SOCKET_PLAYBACK_RECOVERY_AND_CLOSED_SESSION_ISOLATION=PASS');
} finally { socket.close(); globalThis.WebSocket = original; }
