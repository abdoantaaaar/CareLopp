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
  const blob = await response.blob();
  if (!blob.type.startsWith('audio/') || blob.size === 0) {
    throw new ProtectedAudioError('استجابة الصوت غير صالحة.');
  }
  const uri = URL.createObjectURL(blob);
  return { uri, cleanup: async () => URL.revokeObjectURL(uri) };
}
