import { audioRecordingExtension } from './audio-file-type';

export type PlayableVoiceAudio = { uri: string; cleanup: () => Promise<void> };
export type VoiceRecordingData = { bytes: Uint8Array; extension: string; contentType: string };

// TypeScript fallback; Metro selects .native.ts or .web.ts at runtime.
export async function readVoiceRecording(uri: string): Promise<VoiceRecordingData> {
  const response = await fetch(uri);
  if (!response.ok) throw new Error('تعذر قراءة التسجيل.');
  const blob = await response.blob();
  const contentType = blob.type.split(';', 1)[0] || 'audio/webm';
  const extension = audioRecordingExtension(contentType);
  return { bytes: new Uint8Array(await blob.arrayBuffer()), extension, contentType };
}

export async function createPlayableVoiceAudio(
  bytes: Uint8Array,
  contentType = 'audio/mpeg',
): Promise<PlayableVoiceAudio> {
  const blob = new Blob([bytes as BlobPart], { type: contentType });
  const uri = URL.createObjectURL(blob);
  return { uri, cleanup: async () => URL.revokeObjectURL(uri) };
}

