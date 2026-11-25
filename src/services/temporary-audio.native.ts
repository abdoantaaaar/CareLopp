import { File } from 'expo-file-system';

export async function deleteTemporaryAudio(uri: string | null | undefined) {
  if (!uri) return;

  try {
    const file = new File(uri);
    if (file.exists) file.delete();
  } catch {
    // Cleanup must never hide the transcription result or break cancellation.
  }
}
