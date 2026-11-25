import { fetch } from 'expo/fetch';
import * as Linking from 'expo-linking';
import { File, Paths } from 'expo-file-system';

export async function openProtectedDocument(url: string, token: string, filename: string) {
  const response = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('تعذر فتح المستند المحمي.');
  const bytes = await response.bytes();
  if (!bytes.length) throw new Error('المستند فارغ أو غير متاح.');
  const safeName = filename.replace(/[^\w.\-ا-ي ]/g, '_');
  const file = new File(Paths.cache, `careloop-${Date.now()}-${safeName}`);
  await file.write(bytes);
  await Linking.openURL(file.uri);
}
