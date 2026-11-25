/** Match the actual audio container, including Safari's MP4 recordings. */
export function audioRecordingExtension(contentType: string) {
  const mime = contentType.split(';', 1)[0].toLowerCase();
  if (mime.includes('mp4') || mime.includes('m4a')) return 'm4a';
  if (mime.includes('mpeg') || mime.includes('mp3')) return 'mp3';
  if (mime.includes('ogg')) return 'ogg';
  if (mime.includes('wav')) return 'wav';
  if (mime.includes('flac')) return 'flac';
  return 'webm';
}
