import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

async function load(path) {
  const source = readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
  let code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 } }).outputText;
  if (code.includes('./audio-file-type')) {
    const helper = ts.transpileModule(readFileSync(new URL('../src/services/audio-file-type.ts', import.meta.url), 'utf8'), { compilerOptions: { module: ts.ModuleKind.ES2022 } }).outputText;
    const url = `data:text/javascript;base64,${Buffer.from(helper).toString('base64')}`;
    code = code.replace(/from ['"]\.\/audio-file-type['"]/g, `from '${url}'`);
  }
  return import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
}
const { VoiceActivityDetector, DOCTOR_VOICE_ACTIVITY_CONFIG } = await load('src/services/voice-call-state.ts');
const doctor = new VoiceActivityDetector(DOCTOR_VOICE_ACTIVITY_CONFIG);
const patient = new VoiceActivityDetector();
for (const detector of [doctor, patient]) {
  detector.reset(0); detector.update(-20, 100); detector.update(-20, 200); detector.update(-20, 800);
}
assert.equal(doctor.update(-70, 2100), 'end_turn');
assert.equal(patient.update(-70, 2100), 'continue');
assert.equal(patient.update(-70, 4100), 'end_turn');
console.log('DOCTOR_FAST_TURN_AND_PATIENT_PAUSES=PASS');

const { readVoiceRecording } = await load('src/services/voice-audio-file.web.ts');
const realFetch = globalThis.fetch;
try {
  for (const [mime, extension] of [['audio/mp4', 'm4a'], ['audio/webm;codecs=opus', 'webm'], ['audio/mpeg', 'mp3']]) {
    globalThis.fetch = async () => ({ ok: true, blob: async () => new Blob(['synthetic-audio'], { type: mime }) });
    const recording = await readVoiceRecording('blob:synthetic');
    assert.equal(recording.extension, extension);
    assert.equal(recording.bytes.byteLength, 15);
  }
} finally { globalThis.fetch = realFetch; }
console.log('WEB_RECORDING_MIME_TYPES=PASS');
