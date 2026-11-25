import Ionicons from '@expo/vector-icons/Ionicons';
import { Image } from 'expo-image';
import { useEffect, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { prescriptionImageSource } from '@/services/api-client';
import type { Prescription } from '@/types';
import { formatArabicDate } from '@/utils/format';
import { colors, radii, spacing } from '@/theme';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

type ImageSource = { uri: string; headers?: { Authorization: string } };

export function PrescriptionCard({ prescription }: { prescription: Prescription }) {
  const [front, setFront] = useState<ImageSource | null>(null);
  const [back, setBack] = useState<ImageSource | null>(null);
  const [viewer, setViewer] = useState<ImageSource | null>(null);
  useEffect(() => {
    let active = true;
    void prescriptionImageSource(prescription.id, 'front').then((source) => { if (active) setFront(source as ImageSource); });
    if (prescription.hasBack) void prescriptionImageSource(prescription.id, 'back').then((source) => { if (active) setBack(source as ImageSource); });
    return () => { active = false; };
  }, [prescription.hasBack, prescription.id]);
  return <>
    <AppCard style={styles.card}>
      <View style={styles.header}><View style={styles.date}><Ionicons color={colors.primary} name="calendar-outline" size={18} /><AppText variant="label">{formatArabicDate(prescription.createdAt)}</AppText></View><View style={styles.copy}><AppText variant="label">روشتة طبية</AppText>{prescription.doctorName ? <AppText color={colors.textSecondary} variant="caption">{prescription.doctorName}</AppText> : null}</View></View>
      <View style={styles.images}>
        {front ? <PrescriptionThumb label="الوجه الأمامي" onPress={() => setViewer(front)} source={front} /> : null}
        {back ? <PrescriptionThumb label="الوجه الخلفي" onPress={() => setViewer(back)} source={back} /> : null}
      </View>
      <View style={styles.notice}><Ionicons color={colors.textSecondary} name="information-circle-outline" size={16} /><AppText color={colors.textSecondary} variant="caption">الصورة محفوظة كما رُفعت ولم يتم تحليلها آليًا.</AppText></View>
    </AppCard>
    <Modal animationType="fade" onRequestClose={() => setViewer(null)} visible={Boolean(viewer)}>
      <SafeAreaView style={styles.viewer}><Pressable onPress={() => setViewer(null)} style={styles.close}><Ionicons color={colors.white} name="close" size={28} /></Pressable><ScrollView centerContent contentContainerStyle={styles.zoomContent} maximumZoomScale={4} minimumZoomScale={1}>{viewer ? <Image contentFit="contain" source={viewer} style={styles.fullImage} /> : null}</ScrollView></SafeAreaView>
    </Modal>
  </>;
}

function PrescriptionThumb({ source, label, onPress }: { source: ImageSource; label: string; onPress: () => void }) {
  return <Pressable onPress={onPress} style={styles.thumbWrap}><Image contentFit="cover" source={source} style={styles.thumb} /><View style={styles.thumbLabel}><Ionicons color={colors.white} name="expand-outline" size={15} /><AppText color={colors.white} variant="caption">{label}</AppText></View></Pressable>;
}

const styles = StyleSheet.create({
  card: { gap: spacing.md }, header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md }, date: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs }, copy: { alignItems: 'flex-end' }, images: { flexDirection: 'row-reverse', gap: spacing.sm },
  thumbWrap: { flex: 1, minHeight: 190, borderRadius: radii.md, overflow: 'hidden', backgroundColor: colors.background }, thumb: { width: '100%', height: 190 }, thumbLabel: { position: 'absolute', left: spacing.sm, right: spacing.sm, bottom: spacing.sm, backgroundColor: 'rgba(25,25,25,0.72)', borderRadius: radii.sm, padding: spacing.sm, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.xs },
  notice: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.xs }, viewer: { flex: 1, backgroundColor: '#111' }, close: { position: 'absolute', top: 50, left: 18, zIndex: 2, width: 48, height: 48, borderRadius: 24, backgroundColor: 'rgba(0,0,0,.65)', alignItems: 'center', justifyContent: 'center' }, zoomContent: { flexGrow: 1, alignItems: 'center', justifyContent: 'center' }, fullImage: { width: '100%', height: '90%' },
});
