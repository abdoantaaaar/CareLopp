export type VoiceCallState =
  | 'idle'
  | 'connecting'
  | 'assistant_speaking'
  | 'listening'
  | 'patient_speaking'
  | 'processing_audio'
  | 'assistant_thinking'
  | 'generating_speech'
  | 'paused'
  | 'error'
  | 'ended';

export type VoiceCallEvent =
  | 'CONNECT'
  | 'ASSISTANT_SPEAK'
  | 'LISTEN'
  | 'PATIENT_SPEAK'
  | 'PROCESS_AUDIO'
  | 'THINK'
  | 'GENERATE_SPEECH'
  | 'PAUSE'
  | 'FAIL'
  | 'END'
  | 'RESET';

const eventTargets: Record<VoiceCallEvent, VoiceCallState> = {
  CONNECT: 'connecting',
  ASSISTANT_SPEAK: 'assistant_speaking',
  LISTEN: 'listening',
  PATIENT_SPEAK: 'patient_speaking',
  PROCESS_AUDIO: 'processing_audio',
  THINK: 'assistant_thinking',
  GENERATE_SPEECH: 'generating_speech',
  PAUSE: 'paused',
  FAIL: 'error',
  END: 'ended',
  RESET: 'idle',
};

export function nextVoiceCallState(_current: VoiceCallState, event: VoiceCallEvent): VoiceCallState {
  return eventTargets[event];
}

export interface VoiceActivityConfig {
  speechThresholdDb: number;
  requiredSpeechSamples: number;
  minimumSpeechMs: number;
  silenceToEndMs: number;
  noSpeechTimeoutMs: number;
  maximumTurnMs: number;
}

export const DEFAULT_VOICE_ACTIVITY_CONFIG: VoiceActivityConfig = {
  speechThresholdDb: -42,
  requiredSpeechSamples: 2,
  minimumSpeechMs: 900,
  silenceToEndMs: 3_200,
  noSpeechTimeoutMs: 30_000,
  maximumTurnMs: 55_000,
};

// Doctor questions are short. Keep the patient's longer storytelling pauses.
export const DOCTOR_VOICE_ACTIVITY_CONFIG: VoiceActivityConfig = {
  ...DEFAULT_VOICE_ACTIVITY_CONFIG,
  minimumSpeechMs: 400,
  silenceToEndMs: 1200,
};

export type VoiceActivityDecision = 'continue' | 'speech_started' | 'end_turn' | 'no_speech';

export class VoiceActivityDetector {
  private listeningStartedAt = 0;
  private speechStartedAt: number | null = null;
  private lastSpeechAt: number | null = null;
  private consecutiveSpeechSamples = 0;
  private terminalDecision = false;

  constructor(private readonly config: VoiceActivityConfig = DEFAULT_VOICE_ACTIVITY_CONFIG) {}

  reset(now = Date.now()) {
    this.listeningStartedAt = now;
    this.speechStartedAt = null;
    this.lastSpeechAt = null;
    this.consecutiveSpeechSamples = 0;
    this.terminalDecision = false;
  }

  update(metering: number | undefined, now = Date.now()): VoiceActivityDecision {
    if (this.terminalDecision) return 'continue';
    if (metering === undefined || !Number.isFinite(metering)) {
      if (!this.speechStartedAt && now - this.listeningStartedAt >= this.config.noSpeechTimeoutMs) {
        this.terminalDecision = true;
        return 'no_speech';
      }
      return 'continue';
    }

    const speech = metering >= this.config.speechThresholdDb;
    if (this.speechStartedAt === null) {
      this.consecutiveSpeechSamples = speech ? this.consecutiveSpeechSamples + 1 : 0;
      if (this.consecutiveSpeechSamples >= this.config.requiredSpeechSamples) {
        this.speechStartedAt = now;
        this.lastSpeechAt = now;
        return 'speech_started';
      }
      if (now - this.listeningStartedAt >= this.config.noSpeechTimeoutMs) {
        this.terminalDecision = true;
        return 'no_speech';
      }
      return 'continue';
    }

    if (speech) this.lastSpeechAt = now;
    const speechDuration = now - this.speechStartedAt;
    if (speechDuration >= this.config.maximumTurnMs) {
      this.terminalDecision = true;
      return 'end_turn';
    }
    if (
      speechDuration >= this.config.minimumSpeechMs
      && this.lastSpeechAt !== null
      && now - this.lastSpeechAt >= this.config.silenceToEndMs
    ) {
      this.terminalDecision = true;
      return 'end_turn';
    }
    return 'continue';
  }
}

export interface VoiceTurnLatency {
  endOfSpeechMs: number;
  transcriptionMs: number;
  conversationMs: number;
  speechSynthesisMs: number;
  playbackStartupMs: number | null;
}
