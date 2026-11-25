export async function openProtectedDocument(url: string, token: string, _filename: string) {
  const response = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('تعذر فتح المستند المحمي.');
  const blob = await response.blob();
  if (!blob.size) throw new Error('المستند فارغ أو غير متاح.');
  const objectUrl = URL.createObjectURL(blob);
  window.open(objectUrl, '_blank', 'noopener,noreferrer');
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}
