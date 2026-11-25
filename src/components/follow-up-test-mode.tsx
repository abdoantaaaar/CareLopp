import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';

import {
  apiClient,
  authTokenStore,
  type DemoClock,
  type PatientFollowUpOpportunity,
} from '@/services/api-client';
import { colors, spacing } from '@/theme';

import { AppButton } from './ui/app-button';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

function formatCountdown(seconds: number | null) {
  if (seconds === null) return '--:--';
  const safe = Math.max(0, seconds);
  const minutes = Math.floor(safe / 60).toString().padStart(2, '0');
  const remainder = Math.floor(safe % 60).toString().padStart(2, '0');
  return `${minutes}:${remainder}`;
}

export function FollowUpTestMode({ patientName }: { patientName?: string }) {
  const [clock, setClock] = useState<DemoClock | null>(null);
  const [followups, setFollowups] = useState<PatientFollowUpOpportunity[]>([]);
  const [remainingSeconds, setRemainingSeconds] = useState<number | null>(null);
  const [busy, setBusy] = useState('');
  const popupShownFor = useRef('');

  const load = useCallback(async () => {
    const token = await authTokenStore.get();
    if (!token) return;
    try {
      const [nextClock, nextFollowups] = await Promise.all([
        apiClient.getDemoClock(token),
        apiClient.patientFollowUps(token),
      ]);
      setClock(nextClock);
      setRemainingSeconds(nextClock.countdown_seconds);
      setFollowups(nextFollowups);
    } catch (reason) {
      if ((reason as { status?: number }).status === 404) {
        setClock(null);
        return;
      }
      throw reason;
    }
  }, []);

  useFocusEffect(useCallback(() => {
    const timer = setTimeout(() => {
      void load().catch(() => setClock(null));
    }, 0);
    return () => clearTimeout(timer);
  }, [load]));

  useEffect(() => {
    if (!clock || clock.countdown_seconds === null || clock.countdown_seconds <= 0) return;
    const deadline = Date.now() + clock.countdown_seconds * 1000;
    const update = () => {
      const next = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setRemainingSeconds(next);
      if (next === 0) void load().catch(() => undefined);
    };
    const timer = setInterval(update, 250);
    return () => clearInterval(timer);
  }, [clock, load]);

  const target = useMemo(
    () => followups.find((item) => item.id === clock?.next_follow_up_id)
      ?? followups.find((item) => item.available),
    [clock?.next_follow_up_id, followups],
  );

  const perform = async (action: string, request: (token: string) => Promise<DemoClock>) => {
    setBusy(action);
    try {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const nextClock = await request(token);
      setClock(nextClock);
      setRemainingSeconds(nextClock.countdown_seconds);
      setFollowups(await apiClient.patientFollowUps(token));
    } catch (reason) {
      Alert.alert('تعذر تشغيل وضع الاختبار', reason instanceof Error ? reason.message : 'حاول مرة أخرى.');
    } finally {
      setBusy('');
    }
  };

  const startFollowUp = useCallback(async () => {
    if (!target?.available) return;
    setBusy('start');
    try {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const result = await apiClient.startPatientFollowUp(token, target.id);
      router.push({
        pathname: '/patient/onboarding/conversation',
        params: { sessionId: result.session.session_id },
      } as unknown as Href);
    } catch (reason) {
      Alert.alert('تعذر بدء المتابعة', reason instanceof Error ? reason.message : 'حاول مرة أخرى.');
    } finally {
      setBusy('');
    }
  }, [target]);

  useEffect(() => {
    if (!target?.available || popupShownFor.current === target.id) return;
    popupShownFor.current = target.id;
    Alert.alert(
      '📞 معاد المتابعة جه',
      `يا ${patientName?.split(/\s+/)[0] || 'محمد'}، تحب تبدأ مكالمة جديدة مع CareLoop؟`,
      [
        { text: 'بعدين', style: 'cancel' },
        { text: 'ابدأ المكالمة', onPress: () => void startFollowUp() },
      ],
    );
  }, [patientName, startFollowUp, target]);

  if (!clock?.enabled) return null;

  return (
    <AppCard style={styles.card}>
      <View style={styles.titleRow}>
        <View style={styles.titleCopy}>
          <AppText color={colors.warning} variant="label">وضع التجربة</AppText>
          <AppText color={colors.textSecondary} variant="caption">
            مؤقت تجريبي للحسابات المصرّح لها فقط.
          </AppText>
        </View>
        <Ionicons color={colors.warning} name="timer-outline" size={25} />
      </View>

      <View style={styles.buttonRow}>
        {([1, 2, 3] as const).map((minutes) => (
          <AppButton
            compact
            key={minutes}
            loading={busy === `schedule-${minutes}`}
            onPress={() => void perform(
              `schedule-${minutes}`,
              (token) => apiClient.scheduleDemoFollowUp(token, minutes),
            )}
            title={`بعد ${minutes} ${minutes === 1 ? 'دقيقة' : 'دقائق'}`}
            variant="outline"
          />
        ))}
      </View>

      <View style={styles.countdown}>
        <AppText color={colors.textSecondary}>المتابعة القادمة</AppText>
        <AppText style={styles.counter} variant="title">{formatCountdown(remainingSeconds)}</AppText>
      </View>

      {target?.available ? (
        <AppButton
          icon="call-outline"
          loading={busy === 'start'}
          onPress={() => void startFollowUp()}
          title={target.status === 'in_progress' ? 'كمّل مكالمة المتابعة' : 'ابدأ مكالمة المتابعة'}
        />
      ) : null}

      <View style={styles.buttonRow}>
        <AppButton
          compact
          loading={busy === 'skip'}
          onPress={() => void perform('skip', apiClient.skipDemoFollowUpWaiting)}
          title="تخطّي الانتظار"
          variant="secondary"
        />
        <AppButton
          compact
          loading={busy === 'reset'}
          onPress={() => void perform('reset', apiClient.resetDemoClock)}
          title="إعادة المؤقت"
          variant="ghost"
        />
      </View>
    </AppCard>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing.sm, backgroundColor: colors.card, borderColor: colors.border, padding: spacing.md },
  titleRow: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm },
  titleCopy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  buttonRow: { flexDirection: 'row-reverse', flexWrap: 'wrap', gap: spacing.sm },
  countdown: { alignItems: 'center', gap: spacing.xs, paddingVertical: spacing.sm },
  counter: { color: colors.primary, fontVariant: ['tabular-nums'] },
});
