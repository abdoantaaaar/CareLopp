import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { apiClient, authTokenStore, type OnboardingStatusResponse, type PatientFollowUpOpportunity, type PatientTimelineEvent } from '@/services/api-client';
import { colors, radii, spacing } from '@/theme';
import { useDemo } from '@/state/demo-context';
import { initialCallDestination, selectPatientDashboardAction } from '@/services/patient-dashboard';
import { shouldPromptForOnboarding } from '@/services/onboarding-prompt-session';
import { AppButton } from './ui/app-button';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

type DashboardData = {
  onboarding: OnboardingStatusResponse;
  followUps: PatientFollowUpOpportunity[];
  timeline: PatientTimelineEvent[];
};

const onboardingPath = '/patient/onboarding/welcome' as Href;
const timelinePath = '/patient/(tabs)/timeline' as Href;

function arabicDateTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'موعدها هيتحدد من التطبيق';
  return date.toLocaleString('ar-EG', {
    weekday: 'long', day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit',
  });
}

function remainingLabel(totalSeconds: number) {
  const seconds = Math.max(0, totalSeconds);
  const days = Math.floor(seconds / 86_400);
  const hours = Math.floor((seconds % 86_400) / 3_600);
  const minutes = Math.floor((seconds % 3_600) / 60);
  if (days) return `متبقي ${days} ${days === 1 ? 'يوم' : 'أيام'}`;
  if (hours) return `متبقي ${hours} ساعة و${minutes} دقيقة`;
  if (minutes) return `متبقي ${minutes} دقيقة`;
  return 'متبقي أقل من دقيقة';
}

export function PatientHomeActionCard() {
  const { state, refreshState } = useDemo();
  const accountId = state.currentUser?.id ?? '';
  const focused = useRef(false);
  const redirectRequested = useRef(false);
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [now, setNow] = useState(0);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const token = await authTokenStore.get();
    if (!token) throw new Error('انتهت جلسة الدخول. سجّل الدخول مرة تانية.');
    const [onboarding, followUps, timeline] = await Promise.all([
      apiClient.onboardingStatus(token),
      apiClient.patientFollowUps(token),
      apiClient.patientTimeline(token),
    ]);
    setNow(Date.now());
    setData({ onboarding, followUps, timeline });
    setError('');
    const destination = initialCallDestination(onboarding, timeline);
    if (focused.current && !redirectRequested.current && shouldPromptForOnboarding(accountId) && destination) {
      redirectRequested.current = true;
      router.replace(destination);
    }
  }, [accountId]);

  useFocusEffect(useCallback(() => {
    let active = true;
    focused.current = true;
    redirectRequested.current = false;
    const refresh = () => {
      void load().catch((reason) => {
        if (!active) return;
        const status = reason && typeof reason === 'object' && 'status' in reason ? (reason as { status?: number }).status : undefined;
        setData(null);
        setError(reason instanceof Error ? reason.message : 'تعذر تحديث متابعة حالتك.');
        if (status === 401) void refreshState().catch(() => undefined);
      }).finally(() => { if (active) setLoading(false); });
    };
    refresh();
    const interval = setInterval(refresh, 30_000);
    return () => { active = false; focused.current = false; clearInterval(interval); };
  }, [load, refreshState]));

  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(interval);
  }, []);

  const startFollowUp = async (item: PatientFollowUpOpportunity) => {
    setBusy(true);
    setError('');
    try {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول. سجّل الدخول مرة تانية.');
      const result = await apiClient.startPatientFollowUp(token, item.id);
      router.push({ pathname: '/patient/onboarding/conversation', params: { sessionId: result.session.session_id } } as unknown as Href);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تعذر بدء المتابعة. حاول مرة تانية.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <AppCard blur style={styles.card} accessibilityLabel="تحميل حالة المتابعة">
      <ActivityIndicator color={colors.primary} />
      <AppText color={colors.textSecondary}>بنحدّث حالة متابعتك…</AppText>
    </AppCard>;
  }

  if (!data) {
    return <AppCard blur style={styles.card}>
      <View style={styles.row}>
        <View style={styles.copy}>
          <AppText variant="heading">متابعة حالتك</AppText>
          <AppText color={colors.danger}>{error || 'تعذر تحميل بيانات المتابعة.'}</AppText>
        </View>
        <Ionicons color={colors.danger} name="alert-circle-outline" size={25} />
      </View>
      <AppButton compact onPress={() => { setLoading(true); void load().catch((reason) => setError(reason instanceof Error ? reason.message : 'تعذر تحديث البيانات.')).finally(() => setLoading(false)); }} title="حاول تاني" variant="outline" />
    </AppCard>;
  }

  const action = selectPatientDashboardAction(data.onboarding, data.followUps, data.timeline);

  if (action.kind === 'review') {
    return <ActionCard icon="document-text-outline" title="تقريرك محتاج مراجعة" description="راجع المعلومات اللي اتسجلت في مكالمتك قبل تأكيدها." tone="warning">
      <AppButton icon="arrow-forward" onPress={() => router.push({ pathname: '/patient/onboarding/review', params: action.sessionId ? { sessionId: action.sessionId } : {} } as Href)} title="راجع التقرير" variant="secondary" />
    </ActionCard>;
  }

  if (action.kind === 'followup_due') {
    const next = action.opportunity;
    return <ActionCard icon="call-outline" title="حان موعد متابعتك" description="ابدأ مكالمة قصيرة علشان نعرف تطورات حالتك." tone="success">
      <AppText color={colors.textSecondaryOnDark} style={styles.date}>{arabicDateTime(next.effective_due_at)}</AppText>
      <AppButton icon="call-outline" loading={busy} onPress={() => void startFollowUp(next)} title={next.status === 'in_progress' ? 'كمّل المتابعة' : 'ابدأ المتابعة'} variant="secondary" />
    </ActionCard>;
  }

  if (action.kind === 'followup_scheduled') {
    const next = action.opportunity;
    const seconds = Math.ceil((new Date(next.effective_due_at).getTime() - now) / 1000);
    return <ActionCard icon="calendar-outline" title="متابعتك القادمة" description={arabicDateTime(next.effective_due_at)} tone="default">
      <View style={styles.statusLine}>
        <View style={styles.statusDot} />
        <AppText color={colors.textSecondaryOnDark} variant="label">مجدولة · {remainingLabel(seconds)}</AppText>
      </View>
      <AppText color={colors.textSecondaryOnDark} variant="caption">زر بدء المكالمة هيظهر لما المتابعة تبقى متاحة.</AppText>
      <AppButton compact onPress={() => router.push(timelinePath)} title="عرض المتابعات" variant="secondary" />
    </ActionCard>;
  }

  if (action.kind === 'followup_completed') {
    return <ActionCard icon="checkmark-circle-outline" title="تمت المتابعة بنجاح" description={action.report?.title ?? 'تم تأكيد تقرير المتابعة، وتقدر تراجعه من سجل متابعاتك.'} tone="success">
      <AppText color={colors.textSecondaryOnDark} variant="caption">التقرير منقول عنك، وغير متحقق طبيًا.</AppText>
      <AppButton compact icon="document-text-outline" onPress={() => router.push(timelinePath)} title="عرض التقرير" variant="secondary" />
    </ActionCard>;
  }

  if (action.kind === 'start_initial' || action.kind === 'resume_initial') {
    const continuing = action.kind === 'resume_initial';
    return <ActionCard icon="mic-outline" title={continuing ? 'كمّل تسجيل زيارتك' : 'ابدأ رحلتك مع CareLoop'} description={continuing ? 'كمّل مكالمتك من آخر نقطة وصلت لها.' : 'ابدأ أول مكالمة علشان تسجل تفاصيل زيارتك وتتابع حالتك.'} tone="default">
      <AppButton icon="call-outline" onPress={() => router.push(onboardingPath)} title={continuing ? 'كمّل المكالمة' : 'ابدأ أول مكالمة'} variant="secondary" />
    </ActionCard>;
  }

  return <ActionCard icon="heart-outline" title="مفيش متابعة مطلوبة حاليًا" description="تقدر ترجع لتقاريرك السابقة في أي وقت." tone="default">
    <AppButton compact icon="git-branch-outline" onPress={() => router.push(timelinePath)} title="تقاريري ومتابعاتي" variant="outline" />
  </ActionCard>;
}

function ActionCard({
  icon, title, description, tone, children,
}: {
  icon: ComponentProps<typeof Ionicons>['name'];
  title: string;
  description: string;
  tone: 'default' | 'success' | 'warning';
  children: ReactNode;
}) {
  return <AppCard tone="navy" style={[styles.card, tone === 'success' && styles.successCard, tone === 'warning' && styles.warningCard]}>
    <View style={styles.row}>
      <View style={styles.copy}>
          <AppText color={colors.textOnDark} variant="heading">{title}</AppText>
          <AppText color={colors.textSecondaryOnDark}>{description}</AppText>
      </View>
      <View style={[styles.icon, tone === 'success' && styles.successIcon, tone === 'warning' && styles.warningIcon]}>
        <Ionicons color={tone === 'success' ? colors.successOnDark : tone === 'warning' ? colors.warningOnDark : colors.assistantGlow} name={icon} size={25} />
      </View>
    </View>
    <View style={styles.actions}>{children}</View>
  </AppCard>;
}

const styles = StyleSheet.create({
  card: { gap: spacing.md },
  row: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  copy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  icon: { width: 48, height: 48, backgroundColor: colors.elevatedNavy, alignItems: 'center', justifyContent: 'center', borderRadius: radii.icon },
  successCard: { borderColor: colors.successOnDark },
  successIcon: { backgroundColor: colors.elevatedNavy },
  warningCard: { borderColor: colors.warningOnDark },
  warningIcon: { backgroundColor: colors.elevatedNavy },
  actions: { gap: spacing.sm },
  date: { textAlign: 'right' },
  statusLine: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm },
  statusDot: { width: 8, height: 8, backgroundColor: colors.warningOnDark, borderRadius: 4 },
});
