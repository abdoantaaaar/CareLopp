import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, StyleSheet, View } from 'react-native';
import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type DemoClock, type PatientFollowUpOpportunity, type PatientTimelineEvent } from '@/services/api-client';
import { colors, radii, spacing } from '@/theme';

export default function PatientTimelineScreen() {
  const [timeline, setTimeline] = useState<PatientTimelineEvent[]>([]);
  const [followups, setFollowups] = useState<PatientFollowUpOpportunity[]>([]);
  const [clock, setClock] = useState<DemoClock | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState('');
  const load = useCallback(async () => {
    const token = await authTokenStore.get(); if (!token) return;
    const [events, opportunities] = await Promise.all([apiClient.patientTimeline(token), apiClient.patientFollowUps(token)]);
    setTimeline(events); setFollowups(opportunities);
    try { setClock(await apiClient.getDemoClock(token)); } catch { setClock(null); }
  }, []);
  useFocusEffect(useCallback(() => { void load().catch((reason) => Alert.alert('تعذر تحديث المتابعات', reason instanceof Error ? reason.message : 'حاول مرة أخرى.')); }, [load]));
  useEffect(() => {
    const timer = setTimeout(() => {
      void load().catch((reason) => Alert.alert('تعذر تحميل المتابعات', reason instanceof Error ? reason.message : 'حاول مرة أخرى.')).finally(() => setLoading(false));
    }, 0);
    return () => clearTimeout(timer);
  }, [load]);
  const start = async (item: PatientFollowUpOpportunity) => { setBusyId(item.id); try { const token = await authTokenStore.get(); if (!token) return; const result = await apiClient.startPatientFollowUp(token, item.id); router.push({ pathname: '/patient/onboarding/conversation', params: { sessionId: result.session.session_id } } as unknown as Href); } catch (reason) { Alert.alert('تعذر بدء المتابعة', reason instanceof Error ? reason.message : 'حاول مرة أخرى.'); } finally { setBusyId(''); } };
  const changeClock = async (days?: number) => { try { const token = await authTokenStore.get(); if (!token) return; setClock(days ? await apiClient.advanceDemoClock(token, days) : await apiClient.resetDemoClock(token)); await load(); } catch (reason) { Alert.alert('وضع التجربة غير متاح', reason instanceof Error ? reason.message : 'الحساب غير تجريبي.'); } };
  if (loading) return <Screen><ActivityIndicator color={colors.primary} /><AppText style={styles.center}>بنحمّل سجل المتابعة…</AppText></Screen>;
  return <Screen>
    <View style={styles.heading}><AppText variant="title">تقاريري ومتابعاتي</AppText><AppText color={colors.textSecondary}>كل تقرير هنا أكده المريض، لكنه غير متحقق طبيًا.</AppText></View>
    {clock?.enabled ? <AppCard style={styles.demo}><AppText color={colors.warning} variant="label">وقت المتابعة — +{clock.offset_days} يوم</AppText><AppText color={colors.textSecondary}>{new Date(clock.effective_now).toLocaleString('ar-EG')}</AppText><View style={styles.row}><AppButton compact onPress={() => void changeClock()} title="إعادة للوقت الحقيقي" variant="outline" /><AppButton compact onPress={() => void changeClock(3)} title="+3 أيام" /></View></AppCard> : null}
    <View style={styles.section}><AppText variant="heading">المتابعات</AppText>{followups.map((item) => <AppCard key={item.id} style={styles.card}><View style={styles.cardHead}><Ionicons color={item.available ? colors.success : colors.inkMuted} name="call-outline" size={24} /><View style={styles.copy}><AppText variant="label">متابعة اليوم {item.interval_days}</AppText><AppText color={colors.textSecondary}>{new Date(item.effective_due_at).toLocaleDateString('ar-EG')} · {statusLabel(item.status)}</AppText></View></View>{item.available ? <View style={styles.row}><AppButton compact loading={busyId === item.id} onPress={() => void start(item)} title={item.status === 'in_progress' ? 'كمّل المكالمة' : 'ابدأ المكالمة'} /><AppButton compact onPress={async () => { const token = await authTokenStore.get(); if (token) { await apiClient.postponePatientFollowUp(token, item.id); await load(); } }} title="أجّل يوم" variant="outline" /></View> : null}</AppCard>)}{!followups.length ? <AppCard><AppText color={colors.textSecondary}>لا توجد متابعات مجدولة بعد تأكيد التقرير الأول.</AppText></AppCard> : null}</View>
    <View style={styles.section}><AppText variant="heading">الخط الزمني</AppText>{timeline.map((event, index) => <View key={event.event_id} style={styles.event}><View style={styles.rail}><View style={styles.dot} />{index < timeline.length - 1 ? <View style={styles.line} /> : null}</View><AppCard style={styles.eventCard}><AppText variant="label">{event.title}</AppText><AppText color={colors.textSecondary}>{new Date(event.occurred_at).toLocaleString('ar-EG')}</AppText>{event.summary.map((item) => <AppText key={item}>• {item}</AppText>)}<AppText color={colors.warning} variant="caption">المصدر: المريض · غير متحقق طبيًا</AppText></AppCard></View>)}{!timeline.length ? <AppCard><AppText color={colors.textSecondary}>لسه مفيش تقارير مؤكدة في الخط الزمني.</AppText></AppCard> : null}</View>
  </Screen>;
}

function statusLabel(status: PatientFollowUpOpportunity['status']) { return ({ scheduled: 'مجدولة', available: 'متاحة الآن', in_progress: 'مكالمة غير مكتملة', completed: 'اكتملت', skipped: 'تم تخطيها', postponed: 'مؤجلة' })[status]; }

const styles = StyleSheet.create({ center: { textAlign: 'center' }, heading: { alignItems: 'flex-end', gap: spacing.xs }, section: { gap: spacing.md }, card: { gap: spacing.md }, cardHead: { flexDirection: 'row', gap: spacing.md, alignItems: 'center' }, copy: { flex: 1, alignItems: 'flex-end' }, row: { flexDirection: 'row-reverse', gap: spacing.sm }, demo: { gap: spacing.sm, backgroundColor: colors.warningSoft, borderColor: colors.warning }, event: { flexDirection: 'row-reverse', gap: spacing.md }, rail: { width: 20, alignItems: 'center' }, dot: { width: 12, height: 12, borderRadius: 6, backgroundColor: colors.primary }, line: { flex: 1, width: 2, backgroundColor: colors.border }, eventCard: { flex: 1, gap: spacing.sm, borderRadius: radii.lg } });
