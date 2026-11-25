export async function deleteTemporaryAudio(uri: string | null | undefined) {
  if (uri?.startsWith('blob:')) URL.revokeObjectURL(uri);
}
