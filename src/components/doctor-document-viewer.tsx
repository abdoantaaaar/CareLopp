import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useEffect, useState } from 'react';
import { Modal, Pressable, SafeAreaView, ScrollView, StyleSheet, View } from 'react-native';

import { apiClient, authTokenStore, prescriptionImageSource } from '@/services/api-client';
import { openProtectedDocument } from '@/services/protected-document';
import { colors, radii, spacing } from '@/theme';
import { AppButton } from './ui/app-button';
import { AppText } from './ui/app-text';

export type DoctorDocumentAttachment = {
  id: string;
  filename: string;
  mimeType: string;
  patientId: string;
  prescriptionId?: string | null;
  side?: string | null;
};

type ImageSource = { uri: string; headers?: { Authorization: string } };

export function DoctorDocumentViewer({ attachments, onClose }: { attachments: DoctorDocumentAttachment[]; onClose: () => void }) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const attachment = attachments[selectedIndex] ?? null;
  const [loadedSource, setLoadedSource] = useState<{ id: string; source: ImageSource }>({ id: '', source: { uri: '' } });
  const [busy, setBusy] = useState(false);
  const isImage = Boolean(attachment?.mimeType.toLowerCase().startsWith('image/'));
  const source = attachment?.id === loadedSource.id ? loadedSource.source : null;

  useEffect(() => {
    let active = true;
    if (!attachment) return () => { active = false; };
    void (async () => {
      const token = await authTokenStore.get();
      if (!token || !active) return;
      const next = attachment.prescriptionId && attachment.side
        ? await prescriptionImageSource(attachment.prescriptionId, attachment.side as 'front' | 'back')
        : { uri: apiClient.doctorDocumentUrl(attachment.id), headers: { Authorization: `Bearer ${token}` } };
      if (active) setLoadedSource({ id: attachment.id, source: next as ImageSource });
    })();
    return () => { active = false; };
  }, [attachment]);

  const openFile = async () => {
    if (!attachment || busy) return;
    const token = await authTokenStore.get();
    if (!token) return;
    setBusy(true);
    try {
      const url = attachment.prescriptionId && attachment.side
        ? apiClient.doctorPrescriptionImageUrl(attachment.prescriptionId, attachment.side)
        : apiClient.doctorDocumentUrl(attachment.id);
      await openProtectedDocument(url, token, attachment.filename);
    } finally {
      setBusy(false);
    }
  };

  return (
      <Modal animationType="fade" onRequestClose={onClose} visible={attachments.length > 0}>
      <SafeAreaView style={styles.container}>
        <View style={styles.header}>
          <AppText color={colors.white} style={styles.title} variant="label">{attachment?.filename ?? 'المستند'}</AppText>
          <Pressable accessibilityLabel="إغلاق المستند" onPress={onClose} style={styles.close}>
            <Ionicons color={colors.white} name="close" size={24} />
          </Pressable>
        </View>
        <ScrollView contentContainerStyle={styles.content} maximumZoomScale={4} minimumZoomScale={1}>
          {isImage && source ? <Image contentFit="contain" source={source} style={styles.image} /> : (
            <View style={styles.filePlaceholder}>
              <Ionicons color={colors.assistantGlow} name="document-text-outline" size={52} />
              <AppText color={colors.white} style={styles.placeholderText}>المستند جاهز للفتح بشكل آمن.</AppText>
            </View>
          )}
        </ScrollView>
        {attachments.length > 1 ? (
          <View style={styles.imageNavigation}>
            <AppButton compact disabled={selectedIndex >= attachments.length - 1} onPress={() => setSelectedIndex((index) => Math.min(index + 1, attachments.length - 1))} title="الصورة التالية" variant="outline" />
            <AppText color={colors.white} variant="caption">{attachment?.side === 'front' ? 'الوجه الأمامي' : attachment?.side === 'back' ? 'الوجه الخلفي' : `صورة ${selectedIndex + 1} من ${attachments.length}`}</AppText>
            <AppButton compact disabled={selectedIndex <= 0} onPress={() => setSelectedIndex((index) => Math.max(index - 1, 0))} title="الصورة السابقة" variant="outline" />
          </View>
        ) : null}
        <View style={styles.actions}>
          <AppButton disabled={busy} loading={busy} icon="open-outline" onPress={() => void openFile()} title={isImage ? 'فتح بالحجم الكامل' : 'فتح / تنزيل المستند'} />
          <AppButton icon="close-outline" onPress={onClose} title="إغلاق" variant="outline" />
        </View>
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.backgroundDeep },
  header: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: spacing.lg, paddingVertical: spacing.md },
  title: { flex: 1, textAlign: 'right' },
  close: { width: 42, height: 42, borderRadius: radii.md, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.elevatedNavy, borderWidth: 1, borderColor: colors.darkBorder },
  content: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: spacing.lg },
  image: { width: '100%', height: 520 },
  filePlaceholder: { alignItems: 'center', gap: spacing.md },
  placeholderText: { textAlign: 'center' },
  actions: { gap: spacing.sm, padding: spacing.lg },
  imageNavigation: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm, paddingHorizontal: spacing.lg },
});
