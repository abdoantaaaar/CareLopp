import { router } from 'expo-router';
import { StyleSheet, View, useWindowDimensions } from 'react-native';

import { CareLoopVoiceOrb } from '@/components/careloop-voice-orb';
import { AppButton } from '@/components/ui/app-button';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { colors, spacing } from '@/theme';

export default function WelcomeScreen() {
  const { width } = useWindowDimensions();
  const wide = width >= 900;

  return (
    <Screen backgroundColor={colors.white} contentStyle={styles.content}>
      <View style={[styles.page, wide && styles.pageWide]}>
        <View style={[styles.hero, wide && styles.heroWide]}>
          <View style={styles.orbFrame}>
            <CareLoopVoiceOrb size={340} state="idle" />
          </View>
          <View style={styles.copy}>
            <AppText color={colors.text} style={styles.title} variant="title">
              رعايتك الصحية، أقرب ليك
            </AppText>
            <AppText color={colors.textSecondary} style={styles.subtitle}>
              تابع زياراتك وتقاريرك الطبية في مكان واحد.
            </AppText>
          </View>
        </View>

        <View style={[styles.actions, wide && styles.actionsWide]}>
          <AppText style={styles.actionsTitle} variant="heading">أهلاً بيك</AppText>
          <View style={[styles.buttonGroup, wide && styles.buttonGroupWide]}>
            <AppButton
              icon="log-in-outline"
              onPress={() => router.push('/auth/login')}
              style={styles.loginButton}
              title="تسجيل الدخول"
            />
            <AppButton
              icon="qr-code-outline"
              onPress={() => router.push('/auth/activate')}
              style={styles.activateButton}
              title="تفعيل حساب المريض"
              variant="secondary"
            />
          </View>
        </View>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { flexGrow: 1, alignItems: 'center', justifyContent: 'center' },
  page: { width: '100%', maxWidth: 600, gap: spacing.xl },
  pageWide: { maxWidth: 1120, flexDirection: 'row-reverse', alignItems: 'stretch', gap: spacing.xxl },
  hero: { minHeight: 400, alignItems: 'center', justifyContent: 'center', gap: spacing.lg },
  heroWide: { flex: 1, minHeight: 500, padding: spacing.xxl },
  orbFrame: { width: '100%', alignItems: 'center', justifyContent: 'center' },
  copy: { width: '100%', alignItems: 'center', gap: spacing.sm, zIndex: 1 },
  title: { textAlign: 'center', fontSize: 28, lineHeight: 40 },
  subtitle: { textAlign: 'center', lineHeight: 26 },
  actions: { gap: spacing.md, paddingHorizontal: spacing.xs },
  actionsWide: { flex: 1, justifyContent: 'center', paddingHorizontal: spacing.xl },
  actionsTitle: { textAlign: 'right' },
  buttonGroup: { gap: spacing.md, marginTop: spacing.sm },
  buttonGroupWide: { gap: spacing.lg },
  loginButton: { backgroundColor: colors.backgroundDeep, borderColor: colors.backgroundDeep },
  activateButton: { backgroundColor: colors.white, borderColor: colors.backgroundDeep },
});
