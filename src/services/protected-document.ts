// Metro selects the .native.ts/.web.ts implementation for the running platform.
// This fallback keeps static TypeScript tooling independent from native modules.
export async function openProtectedDocument(url: string, token: string, _filename: string) {
  const response = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('تعذر فتح المستند المحمي.');
  const blob = await response.blob();
  if (!blob.size) throw new Error('المستند فارغ أو غير متاح.');
  const objectUrl = URL.createObjectURL(blob);
  if (typeof window !== 'undefined') window.open(objectUrl, '_blank', 'noopener,noreferrer');
  setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}
