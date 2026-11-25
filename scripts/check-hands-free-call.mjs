import { readFileSync } from 'node:fs';
import ts from 'typescript';

const root = new URL('../', import.meta.url);
const read = (path) => readFileSync(new URL(path, root), 'utf8');
const stateSource = read('src/services/voice-call-state.ts');
const transpiled = ts.transpileModule(stateSource, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText;
const moduleUrl = `data:text/javascript;base64,${Buffer.from(transpiled).toString('base64')}`;
const { DEFAULT_VOICE_ACTIVITY_CONFIG, VoiceActivityDetector, nextVoiceCallState } = await import(moduleUrl);

const failures = [];
const check = (label, condition) => {
  console.log(`${condition ? 'PASS' : 'FAIL'} ${label}`);
  if (!condition) failures.push(label);
};

check('state machine connect', nextVoiceCallState('idle', 'CONNECT') === 'connecting');
check('state machine listen', nextVoiceCallState('assistant_speaking', 'LISTEN') === 'listening');
check('state machine end', nextVoiceCallState('listening', 'END') === 'ended');
const twoTurnSequence = [
  'CONNECT', 'ASSISTANT_SPEAK', 'LISTEN', 'PATIENT_SPEAK', 'PROCESS_AUDIO', 'THINK',
  'GENERATE_SPEECH', 'ASSISTANT_SPEAK', 'LISTEN', 'PATIENT_SPEAK', 'PROCESS_AUDIO',
  'THINK', 'GENERATE_SPEECH', 'ASSISTANT_SPEAK', 'LISTEN',
];
const afterTwoTurns = twoTurnSequence.reduce((state, event) => nextVoiceCallState(state, event), 'idle');
check('two-turn loop returns to listening', afterTwoTurns === 'listening');
check('natural pause window is at least three seconds', DEFAULT_VOICE_ACTIVITY_CONFIG.silenceToEndMs >= 3_000);
check('patient gets at least thirty seconds to begin', DEFAULT_VOICE_ACTIVITY_CONFIG.noSpeechTimeoutMs >= 30_000);

const config = {
  speechThresholdDb: -40,
  requiredSpeechSamples: 2,
  minimumSpeechMs: 500,
  silenceToEndMs: 1_000,
  noSpeechTimeoutMs: 3_000,
  maximumTurnMs: 5_000,
};
const detector = new VoiceActivityDetector(config);
detector.reset(0);
check('VAD ignores quiet lead-in', detector.update(-60, 100) === 'continue');
check('VAD requires consecutive speech', detector.update(-30, 200) === 'continue');
check('VAD detects speech start', detector.update(-30, 300) === 'speech_started');
check('VAD tolerates short pause', detector.update(-60, 900) === 'continue');
check('VAD ends after configured silence', detector.update(-60, 1_400) === 'end_turn');
check('VAD prevents duplicate terminal submission', detector.update(-60, 1_600) === 'continue');

const silentDetector = new VoiceActivityDetector(config);
silentDetector.reset(0);
check('VAD detects patient silence without upload', silentDetector.update(-70, 3_100) === 'no_speech');

const conversation = read('src/app/patient/onboarding/conversation.tsx');
const voiceSocket = read('src/services/onboarding-voice-socket.ts');
const staticChecks = [
  ['one-tap Start Call', conversation.includes('ابدأ المكالمة') && conversation.includes('startCall')],
  ['automatic metering', conversation.includes('isMeteringEnabled: true') && conversation.includes('recorderState.metering')],
  ['automatic listening', conversation.includes('startListeningRef.current')],
  ['automatic end of turn', conversation.includes("decision === 'end_turn'") && conversation.includes('finalizePatientTurn')],
  ['automatic Whisper', conversation.includes('socket.sendRecording') && voiceSocket.includes("type: 'turn_end'")],
  ['automatic message submission', voiceSocket.includes("type: 'turn_start'") && voiceSocket.includes("type: 'audio_chunk'")],
  ['authenticated WebSocket ticket', voiceSocket.includes('issueOnboardingVoiceTicket') && voiceSocket.includes("type: 'authenticate'") && voiceSocket.includes('issued.ticket')],
  ['binary audio transport', voiceSocket.includes('socket.binaryType') && voiceSocket.includes('.send(chunk.buffer)')],
  ['automatic assistant playback', conversation.includes('await playAssistant(updatedSession, clientRequestId)')],
  ['automatic return to listening', conversation.includes('await startListeningRef.current()')],
  ['playback/recording separation', conversation.includes('await stopAndDiscardRecording()')],
  ['duplicate audio guard', conversation.includes('audioInFlight.current')],
  ['duplicate message guard', conversation.includes('messageInFlight.current')],
  ['mute control', conversation.includes('toggleMute') && conversation.includes('كتم الميكروفون')],
  ['end call cleanup', conversation.includes('endCall') && conversation.includes('await clearVoice()')],
  ['background pause', conversation.includes("AppState.addEventListener('change'")],
  ['text fallback', conversation.includes('بديل نصي لو الصوت أو الشبكة مش متاحين')],
  ['review transition', conversation.includes('/patient/onboarding/review')],
  ['latency measurement', conversation.includes('transcriptionMs') && conversation.includes('speechSynthesisMs')],
  ['spoken transcript hidden', !conversation.includes('<MessageBubble') && !conversation.includes('آخر كلام تم تفريغه')],
  ['bounded same-request retry', conversation.includes('await new Promise((resolve) => setTimeout(resolve, 1_200))') && conversation.includes('existingRequestId ?? requestId()')],
  ['voice failure recovery', conversation.includes('pendingVoice.current') && conversation.includes('حاول تشغيله تاني')],
];
for (const [label, condition] of staticChecks) check(label, condition);

if (failures.length) {
  console.error(`Hands-free checks failed: ${failures.join(', ')}`);
  process.exit(1);
}
