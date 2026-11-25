import { apiBaseUrl, apiClient } from '@/services/api-client';
import { createPlayableVoiceAudio, readVoiceRecording, type PlayableVoiceAudio } from '@/services/voice-audio-file';

export type DoctorAssistantUIAction = { type: 'open_document'; document_id: string; presentation: 'modal' };
type ServerEvent = { type: string; turn_id?: string; code?: string; content_type?: string; assistant_message?: string; patient_id?: string | null; patient_choices?: { patient_id: string; name: string; phone?: string | null }[]; attachments?: { document_id: string; patient_id: string; filename: string; mime_type: string; prescription_id?: string | null; side?: string | null }[]; ui_actions?: DoctorAssistantUIAction[]; proposed_followup?: { patient_id: string; patient_name: string; source_report_id: string; due_at: string; delay_minutes: number } | null };
type Handlers = { onEvent: (event: ServerEvent) => void; onAudio: (turnId: string, audio: PlayableVoiceAudio) => void | Promise<void>; onDisconnect: (reason: string) => void };
const CHUNK_BYTES = 64 * 1024;

function socketBaseUrl() { return apiBaseUrl.replace(/^http:/, 'ws:').replace(/^https:/, 'wss:'); }

export class DoctorAssistantVoiceSocket {
  private socket: WebSocket | null = null;
  private chunks: Uint8Array[] = [];
  private turnId = '';
  private contentType = 'audio/mpeg';
  private queue = Promise.resolve();
  private intentional = false;
  private heartbeat: ReturnType<typeof setInterval> | null = null;
  private selectedPatientId: string | null = null;

  constructor(private readonly handlers: Handlers) {}

  async connect(token: string, patientId?: string | null) {
    this.intentional = false;
    this.selectedPatientId = patientId ?? null;
    const issued = await apiClient.issueDoctorAssistantVoiceTicket(token, patientId);
    await new Promise<void>((resolve, reject) => {
      let ready = false;
      const socket = new WebSocket(`${socketBaseUrl()}${issued.websocket_path}`);
      socket.binaryType = 'arraybuffer'; this.socket = socket;
      const timeout = setTimeout(() => { socket.close(); reject(new Error('اتصال المكالمة أخذ وقت أطول من المتوقع.')); }, 8000);
      socket.onopen = () => socket.send(JSON.stringify({ type: 'authenticate', ticket: issued.ticket }));
      socket.onerror = () => { clearTimeout(timeout); reject(new Error('تعذر فتح مكالمة الطبيب.')); };
      socket.onclose = (event) => { clearTimeout(timeout); this.stopHeartbeat(); this.socket = null; if (!ready) reject(new Error('تعذر تأكيد اتصال مكالمة الطبيب.')); if (!this.intentional) this.handlers.onDisconnect(event.reason || 'انقطع اتصال المكالمة.'); };
      socket.onmessage = (event) => {
        if (typeof event.data === 'string') {
          try { const payload = JSON.parse(event.data) as ServerEvent; if (payload.type === 'session_ready' && !ready) { ready = true; clearTimeout(timeout); this.heartbeat = setInterval(() => { if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'ping' })); }, 20_000); resolve(); } } catch { /* handled by queue */ }
        }
        this.queue = this.queue.then(() => this.handle(event.data)).catch(() => {
          this.chunks = [];
          // A local audio preparation/playback failure is not a disconnected
          // WebSocket. Keep the session alive so the reply can be replayed.
          if (!this.intentional) this.handlers.onEvent({ type: 'recoverable_error', code: 'audio_playback_unavailable' });
        });
      };
    });
  }

  startCall() { this.send({ type: 'call_start' }); }
  replayReply() { this.send({ type: 'replay_response' }); }
  selectPatient(patientId: string | null) {
    if (patientId === this.selectedPatientId || this.socket?.readyState !== WebSocket.OPEN) return false;
    this.selectedPatientId = patientId;
    this.send({ type: 'select_patient', patient_id: patientId });
    return true;
  }

  async sendRecording(uri: string, turnId: string) {
    const recording = await readVoiceRecording(uri);
    const bytes = recording.bytes;
    if (!bytes.byteLength) throw new Error('التسجيل فاضي. اتكلم وحاول تاني.');
    this.send({ type: 'turn_start', turn_id: turnId, filename: `doctor-question.${recording.extension}`, content_type: recording.contentType });
    let sequence = 0;
    for (let offset = 0; offset < bytes.byteLength; offset += CHUNK_BYTES) {
      const chunk = bytes.slice(offset, Math.min(offset + CHUNK_BYTES, bytes.byteLength));
      while (this.requireOpen().bufferedAmount > 512 * 1024) await new Promise((resolve) => setTimeout(resolve, 20));
      this.send({ type: 'audio_chunk', turn_id: turnId, sequence, size: chunk.byteLength });
      this.requireOpen().send(chunk.buffer); sequence += 1;
    }
    this.send({ type: 'turn_end', turn_id: turnId, last_sequence: sequence - 1 });
  }

  close() { this.intentional = true; this.stopHeartbeat(); if (this.socket?.readyState === WebSocket.OPEN) this.send({ type: 'call_end' }); this.socket?.close(1000); this.socket = null; this.chunks = []; }
  private stopHeartbeat() { if (this.heartbeat) clearInterval(this.heartbeat); this.heartbeat = null; }

  private async handle(data: string | ArrayBuffer | Blob) {
    if (this.intentional) return;
    if (typeof data !== 'string') { this.chunks.push(data instanceof ArrayBuffer ? new Uint8Array(data) : new Uint8Array(await data.arrayBuffer())); return; }
    const event = JSON.parse(data) as ServerEvent;
    if (event.type === 'assistant_response' && event.patient_id) this.selectedPatientId = event.patient_id;
    if (event.type === 'assistant_audio_start') { this.chunks = []; this.turnId = event.turn_id ?? ''; this.contentType = event.content_type ?? 'audio/mpeg'; }
    if (event.type === 'assistant_audio_end') { const audio = await createPlayableVoiceAudio(this.merge(), this.contentType); await this.handlers.onAudio(this.turnId, audio); this.chunks = []; }
    this.handlers.onEvent(event);
  }

  private merge() { const output = new Uint8Array(this.chunks.reduce((n, item) => n + item.byteLength, 0)); let offset = 0; for (const item of this.chunks) { output.set(item, offset); offset += item.byteLength; } return output; }
  private send(payload: Record<string, unknown>) { this.requireOpen().send(JSON.stringify(payload)); }
  private requireOpen() { if (!this.socket || this.socket.readyState !== WebSocket.OPEN) throw new Error('اتصال المكالمة غير متاح دلوقتي.'); return this.socket; }
}
