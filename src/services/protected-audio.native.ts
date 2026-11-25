import { fetch } from 'expo/fetch';
import { File, Paths } from 'expo-file-system';

export type ProtectedAudio = {
  uri: string;
  cleanup: () => Promise<void>;
};

export class ProtectedAudioError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

export async function fetchProtectedAudio(url: string, token: string): Promise<ProtectedAudio> {
  const response = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: 'audio/mpeg' },
  });
  if (!response.ok) throw new ProtectedAudioError('تعذر تحميل صوت المساعد.', response.status);
  const contentType = response.headers.get('content-type') ?? '';
  const bytes = await response.bytes();
  if (!contentType.startsWith('audio/') || bytes.length === 0) {
    throw new ProtectedAudioError('استجابة الصوت غير صالحة.');
  }

  const file = new File(
    Paths.cache,
    `careloop-voice-${Date.now()}-${Math.random().toString(36).slice(2, 10)}.mp3`,
  );
  await file.write(bytes);
  return {
    uri: file.uri,
    cleanup: async () => {
      try {
        if (file.exists) file.delete();
      } catch {
        // Cache cleanup must not break the persisted text conversation.
      }
    },
  };
}
