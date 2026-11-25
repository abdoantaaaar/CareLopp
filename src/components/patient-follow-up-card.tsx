import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, AppState, StyleSheet, View } from 'react-native';

import { apiClient, authTokenStore, type PatientFollowUpOpportunity } from '@/services/api-client';
import { colors, radii, spacing } from '@/theme';

import { AppButton } from './ui/app-button';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

function formatArabicDate(value: string) {
  return new Date(value).toLocaleDateString('ar-EG', { day: 'numeric', month: 'long' });
}

export function PatientFollowUpCard() {
  const [items, setItems] = useState<PatientFollowUpOpportunity[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState('');
  const [now, setNow] = useState<number | null>(null);

  const start = useCallback(async (item: PatientFollowUpOpportunity) => {
    setBusyId(item.id);
    try {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const result = await apiClient.startPatientFollowUp(token, item.id);
      router.push({ pathname: '/patient/onboarding/conversation', params: { sessionId: result.session.session_id } } as unknown as Href);
    } catch (reason) {
      Alert.alert('تعذر بدء المتابعة', reason instanceof Error ? reason.message : 'حاول مرة أخرى.');
    } finally {
      setBusyId('');
    }
  }, []);

  const load = useCallback(async () => {
    const token = await authTokenStore.get();
    if (!token) return;
    const next = await apiClient.patientFollowUps(token);
    setItems(next.filter((item) => item.status !== 'completed' && item.status !== 'skipped'));
  }, []);
  useFocusEffect(useCallback(() => { void load().catch(() => undefined); }, [load]));

  useEffect(() => {
    let mounted = true;
    const refresh = () => void load().catch(() => undefined).finally(() => { if (mounted) setLoading(false); });
    refresh();
    const interval = setInterval(refresh, 30_000);
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') refresh();
    });
    return () => { mounted = false; clearInterval(interval); subscription.remove(); };
  }, [load]);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  if (loading) return <AppCard style={styles.card}><ActivityIndicator color={colors.primary} /></AppCard>;
  if (!items.length) return null;
  const next = items[0];
  const available = next.available;
  const secondsLeft = now === null ? null : Math.max(0, Math.ceil((new Date(next.effective_due_at).getTime() - now) / 1000));
  return (
    <AppCard style={[styles.card, available && styles.availableCard]}>
      <View style={styles.header}>
        <View style={styles.copy}>
          <AppText variant="heading">📞 متابعة حالتك مع CareLoop</AppText>
          <AppText color={colors.textSecondary}>
            {available ? 'المتابعة متاحة دلوقتي' : `المتابعة القادمة خلال ${formatCountdown(secondsLeft)}`}
          </AppText>
          <AppText color={colors.textSecondary} variant="caption">
            {formatArabicDate(next.effective_due_at)} · {available ? 'جاهزة للمكالمة' : 'هيظهر زر بدء المكالمة عند الموعد'}
          </AppText>
        </View>
        <View style={styles.icon}><Ionicons color={available ? colors.success : colors.primary} name="call-outline" size={26} /></View>
      </View>
      {available ? (
        <AppButton icon="call-outline" loading={busyId === next.id} onPress={() => void start(next)} title={next.status === 'in_progress' ? 'كمّل مكالمة المتابعة' : 'ابدأ المكالمة'} />
      ) : <AppButton compact onPress={() => router.push('/patient/(tabs)/timeline')} title="عرض المتابعات" variant="outline" />}
    </AppCard>
  );
}

function formatCountdown(totalSeconds: number | null) {
  if (totalSeconds === null) return '...';
  if (totalSeconds < 60) return `${totalSeconds} ثانية`;
  const days = Math.floor(totalSeconds / 86_400);
  const hours = Math.floor((totalSeconds % 86_400) / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (days > 0) return `${days} يوم و${hours} ساعة`;
  if (hours > 0) return `${hours} ساعة و${minutes} دقيقة`;
  return `${minutes} دقيقة و${seconds} ثانية`;
}

const styles = StyleSheet.create({
  card: { gap: spacing.md, borderRadius: radii.lg },
  availableCard: { borderColor: colors.success, backgroundColor: colors.successSoft },
  header: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  copy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  icon: { width: 52, height: 52, borderRadius: 18, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
});
