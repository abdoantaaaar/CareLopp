import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type OnboardingStatusResponse } from '@/services/api-client';
import { dismissOnboardingPrompt } from '@/services/onboarding-prompt-session';
import { useDemo } from '@/state/demo-context';
import { colors, radii, spacing } from '@/theme';

export default function OnboardingWelcomeScreen() {
  const { state } = useDemo();
  const accountId = state.currentUser?.id ?? '';
  const [name, setName] = useState(state.currentUser?.displayName?.split(/\s+/)[0] ?? '');
  const [status, setStatus] = useState<OnboardingStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const token = await authTokenStore.get();
        if (!token) throw new Error('انتهت جلسة الدخول.');
        const [profile, onboarding] = await Promise.all([
          apiClient.patientProfile(token),
          apiClient.onboardingStatus(token),
        ]);
        if (!active) return;
        setName(profile.name.split(/\s+/)[0] || profile.name);
        setStatus(onboarding);
        if (onboarding.status === 'completed') {
          dismissOnboardingPrompt(accountId);
          router.replace('/patient');
        }
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : 'تعذر تحميل حالة استكمال الملف.');
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [accountId]);

  const continueLater = () => {
    dismissOnboardingPrompt(accountId);
    router.replace('/patient');
  };

  return (
    <Screen contentStyle={styles.screen}>
      <View style={styles.hero}>
        <View style={styles.icon}><Ionicons color={colors.primary} name="sparkles" size={34} /></View>
        <AppText variant="title">أهلًا يا {name || 'صديقي'}!</AppText>
        <AppText color={colors.textSecondary} style={styles.center}>
          علشان نساعدك تتابع زيارتك، محتاجين نكمّل شوية معلومات بسيطة. تقدر تحكيلنا بصوتك أو تكتب.
        </AppText>
      </View>
      <AppCard blur style={styles.card}>
        <View style={styles.feature}><Ionicons color={colors.primary} name="mic-outline" size={22} /><AppText style={styles.flex}>احكي بطريقتك وبالعامية المصرية.</AppText></View>
        <View style={styles.feature}><Ionicons color={colors.primary} name="create-outline" size={22} /><AppText style={styles.flex}>راجع التفريغ وعدّله قبل الإرسال.</AppText></View>
        <View style={styles.feature}><Ionicons color={colors.primary} name="shield-checkmark-outline" size={22} /><AppText style={styles.flex}>المعلومات تفضل منقولة عنك وغير مراجعة طبيًا.</AppText></View>
      </AppCard>
      {loading ? <ActivityIndicator color={colors.primary} size="large" /> : null}
      {error ? <AppCard style={styles.error}><AppText color={colors.danger}>{error}</AppText></AppCard> : null}
      <AppButton
        disabled={loading}
        icon={status?.ready_for_review ? 'document-text-outline' : 'arrow-forward'}
        onPress={() => router.push({ pathname: status?.ready_for_review ? '/patient/onboarding/review' : '/patient/onboarding/conversation', params: status?.session_id ? { sessionId: status.session_id } : {} } as Href)}
        title={status?.ready_for_review ? 'مراجعة المعلومات' : status?.has_session ? 'كمّل من مكانك' : 'التالي'}
      />
      <AppButton onPress={continueLater} title="أكمّل بعدين" variant="ghost" />
      <AppButton onPress={() => router.push('/patient/(tabs)/prescriptions')} title="عرض الروشتات" variant="outline" />
    </Screen>
  );
}

const styles = StyleSheet.create({
  screen: { justifyContent: 'center', minHeight: '100%' },
  hero: { alignItems: 'center', gap: spacing.md },
  icon: { width: 76, height: 76, borderRadius: 28, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  center: { textAlign: 'center', maxWidth: 520 },
  card: { gap: spacing.md },
  feature: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  flex: { flex: 1 },
  error: { backgroundColor: colors.dangerSoft, borderColor: colors.danger, borderRadius: radii.md },
});
