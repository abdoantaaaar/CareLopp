import { apiBaseUrl, apiClient } from '@/services/api-client';
import {
  createPlayableVoiceAudio,
  readVoiceRecording,
  type PlayableVoiceAudio,
} from '@/services/voice-audio-file';

type VoiceServerEvent = {
  type: string;
  turn_id?: string;
  code?: string;
  content_type?: string;
  sequence?: number;
  size?: number;
  assistant_message?: string;
  status?: string;
  stage?: string;
  ready_for_review?: boolean;
  transcription_ms?: number;
  conversation_ms?: number;
  audio_transport_ms?: number;
  tts_first_chunk_ms?: number;
  tts_total_ms?: number;
};

export type VoiceSocketHandlers = {
  onEvent: (event: VoiceServerEvent) => void;
  onAudio: (turnId: string, audio: PlayableVoiceAudio, event: VoiceServerEvent) => void | Promise<void>;
  onDisconnect: (reason: string) => void;
};

const AUDIO_CHUNK_BYTES = 64 * 1024;
const MAX_BUFFERED_BYTES = 1024 * 1024;

function combine(chunks: Uint8Array[]) {
  const total = chunks.reduce((size, chunk) => size + chunk.byteLength, 0);
  const output = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    output.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return output;
}

function socketBaseUrl() {
  return apiBaseUrl.replace(/^http:/, 'ws:').replace(/^https:/, 'wss:');
}

export class OnboardingVoiceSocket {
  private socket: WebSocket | null = null;
  private audioChunks: Uint8Array[] = [];
  private audioTurnId = '';
  private audioContentType = 'audio/mpeg';
  private messageQueue = Promise.resolve();
  private closedIntentionally = false;
  private heartbeat: ReturnType<typeof setInterval> | null = null;

  constructor(private readonly handlers: VoiceSocketHandlers) {}

  async connect(token: string, sessionId: string) {
    this.closedIntentionally = false;
    const issued = await apiClient.issueOnboardingVoiceTicket(token, sessionId);
    const url = `${socketBaseUrl()}${issued.websocket_path}`;
    await new Promise<void>((resolve, reject) => {
      const socket = new WebSocket(url);
      socket.binaryType = 'arraybuffer';
      this.socket = socket;
      let settled = false;
      const readyTimeout = setTimeout(() => {
        if (settled) return;
        settled = true;
        socket.close();
        reject(new Error('اتصال المكالمة أخد وقت أطول من المتوقع. حاول تاني.'));
      }, 8000);
      socket.onopen = () => {
        socket.send(JSON.stringify({ type: 'authenticate', ticket: issued.ticket }));
      };
      socket.onerror = () => {
        if (!settled) {
          settled = true;
          clearTimeout(readyTimeout);
          reject(new Error('تعذر فتح اتصال المكالمة الآمن.'));
        }
      };
      socket.onclose = (event) => {
        this.stopHeartbeat();
        this.socket = null;
        if (!settled) {
          settled = true;
          clearTimeout(readyTimeout);
          reject(new Error('تم رفض اتصال المكالمة الآمن.'));
        }
        if (!this.closedIntentionally) this.handlers.onDisconnect(event.reason || 'انقطع اتصال المكالمة.');
      };
      socket.onmessage = (event) => {
        if (!settled && typeof event.data === 'string') {
          try {
            const payload = JSON.parse(event.data) as VoiceServerEvent;
            if (payload.type === 'session_ready') {
              settled = true;
              clearTimeout(readyTimeout);
              this.startHeartbeat();
              resolve();
            }
          } catch {
            // The regular message handler below reports malformed server data.
          }
        }
        this.messageQueue = this.messageQueue.then(() => this.handleMessage(event.data)).catch(() => {
          this.handlers.onDisconnect('تعذر استقبال الصوت من CareLoop.');
        });
      };
    });
  }

  startCall() {
    this.sendJson({ type: 'call_start' });
  }

  async sendRecording(uri: string, turnId: string) {
    const recording = await readVoiceRecording(uri);
    const { bytes, extension: safeExtension, contentType } = recording;
    if (!bytes.byteLength) throw new Error('التسجيل فاضي. اتكلم وحاول تاني.');
    this.sendJson({
      type: 'turn_start', turn_id: turnId, filename: `patient-story.${safeExtension}`,
      content_type: contentType, consent_confirmed: true,
    });
    let sequence = 0;
    for (let offset = 0; offset < bytes.byteLength; offset += AUDIO_CHUNK_BYTES) {
      const chunk = bytes.slice(offset, Math.min(offset + AUDIO_CHUNK_BYTES, bytes.byteLength));
      await this.waitForBackpressure();
      this.sendJson({ type: 'audio_chunk', turn_id: turnId, sequence, size: chunk.byteLength });
      this.requireOpen().send(chunk.buffer);
      sequence += 1;
    }
    this.sendJson({ type: 'turn_end', turn_id: turnId, last_sequence: sequence - 1 });
  }

  close() {
    this.closedIntentionally = true;
    this.stopHeartbeat();
    if (this.socket?.readyState === WebSocket.OPEN) {
      this.sendJson({ type: 'call_end' });
      this.socket.close(1000);
    }
    this.socket = null;
    this.audioChunks = [];
  }

  private async handleMessage(data: string | ArrayBuffer | Blob) {
    if (typeof data !== 'string') {
      const bytes = data instanceof ArrayBuffer
        ? new Uint8Array(data)
        : new Uint8Array(await data.arrayBuffer());
      this.audioChunks.push(bytes);
      return;
    }
    const event = JSON.parse(data) as VoiceServerEvent;
    if (event.type === 'assistant_audio_start') {
      this.audioChunks = [];
      this.audioTurnId = event.turn_id ?? '';
      this.audioContentType = event.content_type ?? 'audio/mpeg';
    }
    if (event.type === 'assistant_audio_end') {
      const audio = await createPlayableVoiceAudio(combine(this.audioChunks), this.audioContentType);
      this.audioChunks = [];
      await this.handlers.onAudio(this.audioTurnId, audio, event);
    }
    this.handlers.onEvent(event);
  }

  private sendJson(payload: Record<string, unknown>) {
    this.requireOpen().send(JSON.stringify(payload));
  }

  private requireOpen() {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
      throw new Error('اتصال المكالمة مش متاح دلوقتي.');
    }
    return this.socket;
  }

  private async waitForBackpressure() {
    while (this.requireOpen().bufferedAmount > MAX_BUFFERED_BYTES) {
      await new Promise((resolve) => setTimeout(resolve, 20));
    }
  }

  private startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeat = setInterval(() => {
      if (this.socket?.readyState === WebSocket.OPEN) {
        this.socket.send(JSON.stringify({ type: 'ping' }));
      }
    }, 20_000);
  }

  private stopHeartbeat() {
    if (this.heartbeat) clearInterval(this.heartbeat);
    this.heartbeat = null;
  }
}
