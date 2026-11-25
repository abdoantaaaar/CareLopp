import { File, Paths } from 'expo-file-system';

export type PlayableVoiceAudio = { uri: string; cleanup: () => Promise<void> };
export type VoiceRecordingData = { bytes: Uint8Array; extension: string; contentType: string };

export async function readVoiceRecording(uri: string): Promise<VoiceRecordingData> {
  const extensionFromUri = uri.split('.').pop()?.split('?')[0]?.toLowerCase();
  const extension = extensionFromUri && ['mp3', 'wav', 'm4a', 'webm', 'ogg', 'flac'].includes(extensionFromUri)
    ? extensionFromUri
    : 'm4a';
  const contentType = extension === 'm4a' ? 'audio/mp4' : `audio/${extension === 'mp3' ? 'mpeg' : extension}`;
  return { bytes: await new File(uri).bytes(), extension, contentType };
}

export async function createPlayableVoiceAudio(bytes: Uint8Array, _contentType = 'audio/mpeg'): Promise<PlayableVoiceAudio> {
  const file = new File(
    Paths.cache,
    `careloop-stream-${Date.now()}-${Math.random().toString(36).slice(2, 10)}.mp3`,
  );
  await file.write(bytes);
  return {
    uri: file.uri,
    cleanup: async () => {
      try {
        if (file.exists) file.delete();
      } catch {
        // Cache cleanup must not break the voice session.
      }
    },
  };
}
