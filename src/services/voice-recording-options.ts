import { RecordingPresets, type RecordingOptions } from 'expo-audio';

// AAC mono on native; the browser's supported speech container on Web.
// Never label Safari MP4 recordings as WebM.
function supportedMimeType() {
  if (typeof MediaRecorder === 'undefined') return 'audio/webm';
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find((type) => MediaRecorder.isTypeSupported(type));
}

export const VOICE_RECORDING_OPTIONS: RecordingOptions = {
  ...RecordingPresets.HIGH_QUALITY,
  isMeteringEnabled: true,
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 64000,
  android: { ...RecordingPresets.HIGH_QUALITY.android, audioSource: 'voice_communication' },
  web: { mimeType: supportedMimeType(), bitsPerSecond: 64000 },
};
