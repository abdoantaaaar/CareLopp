import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';
import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { IconButton } from '@/components/ui/icon-button';
import { Screen } from '@/components/ui/screen';
import { apiClient } from '@/services/api-client';
import { colors, fonts, radii, spacing } from '@/theme';

export default function ForgotPasswordScreen() {
  const [email, setEmail] = useState(''); const [message, setMessage] = useState('');
  const submit = async () => { try { const result = await apiClient.forgotPassword(email.trim()); setMessage(result.delivery_configured ? 'راجع بريدك الإلكتروني.' : 'استعادة كلمة المرور بالبريد غير مفعّلة على الخادم بعد. تواصل مع إدارة العيادة.'); } catch (error) { setMessage(error instanceof Error ? error.message : 'تعذر تنفيذ الطلب.'); } };
  return <Screen contentStyle={styles.content}><View style={styles.page}><View style={styles.top}><IconButton icon="arrow-back" onPress={() => router.back()} /><AppText variant="title">استعادة كلمة المرور</AppText></View><AppCard blur style={styles.form}><AppText color={colors.textSecondary}>أدخل بريد الحساب. لن نعرض إن كان البريد مسجلًا أم لا.</AppText><TextInput autoCapitalize="none" keyboardType="email-address" onChangeText={setEmail} placeholder="name@example.com" placeholderTextColor={colors.inkMuted} style={styles.input} value={email} /><AppButton onPress={() => void submit()} title="متابعة" />{message ? <AppText color={colors.textSecondary}>{message}</AppText> : null}</AppCard></View></Screen>;
}
const styles = StyleSheet.create({ content: { flexGrow: 1, alignItems: 'center', justifyContent: 'center' }, page: { width: '100%', maxWidth: 520, gap: spacing.xl }, top: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }, form: { gap: spacing.lg }, input: { minHeight: 56, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: spacing.md, color: colors.text, fontFamily: fonts.regular, textAlign: 'left', backgroundColor: colors.inputSurface } });
