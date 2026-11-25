import * as Speech from 'expo-speech';

interface SpeechCallbacks {
  onStart?: () => void;
  onDone?: () => void;
  onError?: () => void;
}

let cachedArabicVoice: Speech.Voice | null | undefined;
const greetedIdentitiesThisSession = new Set<string>();

async function getArabicVoice() {
  if (cachedArabicVoice !== undefined) return cachedArabicVoice;
  try {
    const voices = await Speech.getAvailableVoicesAsync();
    cachedArabicVoice =
      voices.find((voice) => voice.language.toLowerCase() === 'ar-eg') ??
      voices.find((voice) => voice.language.toLowerCase().startsWith('ar')) ??
      null;
  } catch {
    cachedArabicVoice = null;
  }
  return cachedArabicVoice;
}

export const speechService = {
  consumeGreeting(identity: string) {
    if (greetedIdentitiesThisSession.has(identity)) return false;
    greetedIdentitiesThisSession.add(identity);
    return true;
  },
  async speakArabic(text: string, callbacks: SpeechCallbacks = {}) {
    const voice = await getArabicVoice();
    if (!voice) return false;
    await Speech.stop();
    Speech.speak(text, {
      language: voice.language,
      voice: voice.identifier,
      rate: 0.9,
      pitch: 1,
      onStart: callbacks.onStart,
      onDone: callbacks.onDone,
      onStopped: callbacks.onDone,
      onError: callbacks.onError,
    });
    return true;
  },
  stop() {
    return Speech.stop();
  },
};

