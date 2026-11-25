import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View, useWindowDimensions } from 'react-native';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { GlassInput } from '@/components/ui/glass-input';
import { IconButton } from '@/components/ui/icon-button';
import { Screen } from '@/components/ui/screen';
import { useDemo } from '@/state/demo-context';
import { colors, fonts, radii, spacing } from '@/theme';

export default function LoginScreen() {
  const { signIn } = useDemo();
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const submit = async () => {
    if (!email.trim() || !password) return setError('أدخل البريد الإلكتروني وكلمة المرور.');
    setLoading(true);
    setError('');
    try {
      const result = await signIn(email.trim(), password);
      if (!result.ok || !result.role) {
        setError(result.message ?? 'تعذر تسجيل الدخول. راجع بياناتك وحاول تاني.');
        return;
      }
      router.replace(result.role === 'doctor' ? '/doctor' : result.role === 'receptionist' ? '/reception' : '/patient');
    } catch {
      setError('تعذر الاتصال بالخدمة دلوقتي. حاول تاني بعد لحظة.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Screen contentStyle={styles.content}>
      <View style={[styles.page, wide && styles.pageWide]}>
        <View style={[styles.brandPanel, wide && styles.brandPanelWide]}>
          <View style={styles.brandTop}>
            <IconButton icon="arrow-back" onPress={() => router.back()} />
          </View>
          <View style={styles.brandCopy}>
            <AppText color={colors.textOnDark} style={styles.brandTitle} variant="title">أهلاً بيك في CareLoop</AppText>
          </View>
        </View>

        <AppCard style={[styles.formPanel, wide && styles.formPanelWide]}>
          <View style={styles.formHeading}>
            <AppText variant="heading">تسجيل الدخول</AppText>
          </View>
          <View style={styles.field}>
            <AppText variant="label">البريد الإلكتروني</AppText>
            <GlassInput autoCapitalize="none" icon="mail-outline" keyboardType="email-address" onChangeText={setEmail} placeholder="name@example.com" style={styles.input} value={email} />
          </View>
          <View style={styles.field}>
            <AppText variant="label">كلمة المرور</AppText>
            <GlassInput
              onChangeText={setPassword}
              onSubmitEditing={() => void submit()}
              placeholder="••••••••"
              secureTextEntry={!showPassword}
              style={styles.input}
              trailing={(
                <Pressable accessibilityRole="button" accessibilityLabel={showPassword ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور'} hitSlop={10} onPress={() => setShowPassword((value) => !value)}>
                  <Ionicons color={colors.inkMuted} name={showPassword ? 'eye-off-outline' : 'eye-outline'} size={21} />
                </Pressable>
              )}
              value={password}
            />
          </View>
          {error ? <AppText color={colors.danger} variant="caption">{error}</AppText> : null}
          <AppButton loading={loading} onPress={() => void submit()} title="دخول" />
          <Pressable onPress={() => router.push('/auth/forgot-password')} style={styles.link}>
            <AppText color={colors.primary} variant="label">نسيت كلمة المرور؟</AppText>
          </Pressable>
          <View style={styles.formDivider} />
          <Pressable onPress={() => router.push('/auth/activate')} style={styles.activateLink}>
            <Ionicons color={colors.primary} name="qr-code-outline" size={18} />
            <AppText color={colors.primary} variant="label">تفعيل حساب مريض باستخدام QR</AppText>
          </Pressable>
        </AppCard>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { flexGrow: 1, alignItems: 'center', justifyContent: 'center' },
  page: { width: '100%', maxWidth: 560, gap: spacing.lg },
  pageWide: { maxWidth: 1120, flexDirection: 'row', alignItems: 'stretch', gap: spacing.xl },
  brandPanel: { minHeight: 152, justifyContent: 'space-between', gap: spacing.lg, padding: spacing.xl, borderRadius: radii.lg, backgroundColor: colors.backgroundDeep },
  brandPanelWide: { flex: 1, minHeight: 440, padding: spacing.xxl },
  brandTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  brandCopy: { gap: spacing.sm, alignItems: 'flex-end' },
  brandTitle: { textAlign: 'right' },
  formPanel: { gap: spacing.lg, padding: spacing.xl },
  formPanelWide: { flex: 1, justifyContent: 'center', padding: spacing.xxl },
  formHeading: { gap: spacing.xs, alignItems: 'flex-end', marginBottom: spacing.sm },
  field: { gap: spacing.sm },
  input: { fontFamily: fonts.regular, textAlign: 'left', writingDirection: 'ltr' },
  link: { minHeight: 40, alignItems: 'center', justifyContent: 'center' },
  formDivider: { height: 1, backgroundColor: colors.border },
  activateLink: { minHeight: 44, flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
});
