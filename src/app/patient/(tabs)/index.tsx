import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useState } from 'react';
import type { ComponentProps } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { FollowUpTestMode } from '@/components/follow-up-test-mode';
import { PatientHomeActionCard } from '@/components/patient-home-action-card';
import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { useDemo } from '@/state/demo-context';
import { colors, fonts, radii, spacing } from '@/theme';

export default function PatientHomeScreen() {
  const { state, activePatient, logout } = useDemo();
  const [accountVisible, setAccountVisible] = useState(false);
  const displayName = state.currentUser?.displayName || activePatient.name;
  const firstName = displayName.trim().split(/\s+/)[0] || 'صديقي';
  const unreadCount = state.notifications.filter((item) => item.role === 'patient' && !item.read).length;

  return (
    <SafeAreaView edges={['top']} style={styles.safe}>
      <ScrollView contentContainerStyle={styles.scrollContent} showsVerticalScrollIndicator={false}>
        <View style={styles.header}>
          <View style={styles.headerActions}>
            <Pressable
              accessibilityLabel={unreadCount ? `الإشعارات، ${unreadCount} غير مقروءة` : 'الإشعارات'}
              accessibilityRole="button"
              onPress={() => router.push('/patient/(tabs)/notifications')}
              style={({ pressed }) => [styles.iconButton, pressed && styles.pressed]}>
              <Ionicons color={colors.white} name="notifications-outline" size={22} />
              {unreadCount > 0 ? <View style={styles.badge}><AppText color={colors.white} style={styles.badgeText}>{unreadCount > 9 ? '9+' : unreadCount}</AppText></View> : null}
            </Pressable>
            <Pressable
              accessibilityLabel="معلومات الحساب وتسجيل الخروج"
              accessibilityRole="button"
              onPress={() => setAccountVisible(true)}
              style={({ pressed }) => [styles.iconButton, pressed && styles.pressed]}>
              <Ionicons color={colors.white} name="person-outline" size={22} />
            </Pressable>
          </View>
          <View style={styles.heading}>
            <AppText color={colors.primary} variant="caption">CARELOOP · رعاية ومتابعة</AppText>
            <AppText variant="title">أهلًا، {firstName}</AppText>
            <AppText color={colors.textSecondary}>تابع حالتك ومواعيدك من مكان واحد.</AppText>
          </View>
        </View>

        <PatientHomeActionCard />

        <View style={styles.shortcutsSection}>
          <AppText variant="heading">وصول سريع</AppText>
          <View style={styles.shortcuts}>
            <Shortcut icon="document-text-outline" label="روشتاتي" onPress={() => router.push('/patient/(tabs)/prescriptions')} />
            <Shortcut icon="call-outline" label="متابعاتي" onPress={() => router.push('/patient/(tabs)/timeline')} />
            <Shortcut icon="git-branch-outline" label="تقاريري" onPress={() => router.push('/patient/(tabs)/timeline')} />
            <Shortcut icon="notifications-outline" label="الإشعارات" onPress={() => router.push('/patient/(tabs)/notifications')} />
          </View>
        </View>

        <FollowUpTestMode patientName={activePatient.name} />
      </ScrollView>

      <Modal animationType="fade" onRequestClose={() => setAccountVisible(false)} transparent visible={accountVisible}>
        <View style={styles.modalBackdrop}>
          <Pressable accessibilityLabel="إغلاق معلومات الحساب" onPress={() => setAccountVisible(false)} style={StyleSheet.absoluteFill} />
          <AppCard blur style={styles.accountCard}>
            <View style={styles.accountHeader}>
              <Pressable accessibilityLabel="إغلاق" accessibilityRole="button" onPress={() => setAccountVisible(false)} style={styles.closeButton}>
                <Ionicons color={colors.textSecondary} name="close" size={21} />
              </Pressable>
              <View style={styles.accountTitle}>
                <AppText variant="heading">حسابك</AppText>
                <AppText color={colors.textSecondary} variant="caption">معلومات الحساب المسجّل</AppText>
              </View>
              <View style={styles.accountAvatar}><Ionicons color={colors.white} name="person-outline" size={23} /></View>
            </View>
            <View style={styles.accountInfo}>
              <AppText color={colors.textSecondary} variant="caption">الاسم</AppText>
              <AppText variant="label">{displayName || '—'}</AppText>
            </View>
            {state.currentUser?.email ? <View style={styles.accountInfo}>
              <AppText color={colors.textSecondary} variant="caption">البريد الإلكتروني</AppText>
              <AppText selectable variant="label">{state.currentUser.email}</AppText>
            </View> : null}
            <AppButton icon="log-out-outline" onPress={() => { setAccountVisible(false); void logout(); }} title="تسجيل الخروج" variant="outline" />
          </AppCard>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

function Shortcut({ icon, label, onPress }: { icon: ComponentProps<typeof Ionicons>['name']; label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={({ pressed }) => [styles.shortcut, pressed && styles.pressed]}>
      <View style={styles.shortcutIcon}>
        <Ionicons color={colors.white} name={icon} size={22} />
      </View>
      <AppText style={styles.shortcutLabel} variant="label">{label}</AppText>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: 'transparent' },
  scrollContent: { paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: 28, gap: spacing.lg, maxWidth: 760, width: '100%', alignSelf: 'center' },
  header: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md, paddingVertical: spacing.sm },
  headerActions: { flexDirection: 'row', gap: spacing.sm },
  heading: { flex: 1, alignItems: 'flex-end', gap: 2 },
  iconButton: { width: 46, height: 46, borderRadius: radii.icon, backgroundColor: colors.backgroundDeep, borderWidth: 1, borderColor: colors.backgroundDeep, alignItems: 'center', justifyContent: 'center' },
  pressed: { opacity: 0.72 },
  badge: { position: 'absolute', top: -4, left: -4, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9, backgroundColor: colors.danger, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.white },
  badgeText: { fontFamily: fonts.bold, fontSize: 10, lineHeight: 14, textAlign: 'center' },
  shortcutsSection: { gap: spacing.sm },
  shortcuts: { flexDirection: 'row-reverse', flexWrap: 'wrap', gap: spacing.sm },
  shortcut: { flexGrow: 1, flexBasis: '46%', minWidth: 132, minHeight: 90, paddingHorizontal: spacing.xs, paddingVertical: spacing.md, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: radii.button, alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
  shortcutIcon: { position: 'relative', width: 48, height: 48, backgroundColor: colors.backgroundDeep, borderRadius: radii.icon, alignItems: 'center', justifyContent: 'center' },
  shortcutLabel: { textAlign: 'center', fontSize: 12, lineHeight: 18 },
  modalBackdrop: { flex: 1, padding: spacing.lg, justifyContent: 'center', alignItems: 'center', backgroundColor: 'rgba(1, 8, 30, 0.72)' },
  accountCard: { width: '100%', maxWidth: 460, gap: spacing.md },
  accountHeader: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  accountTitle: { flex: 1, alignItems: 'flex-end' },
  accountAvatar: { width: 44, height: 44, backgroundColor: colors.backgroundDeep, borderRadius: radii.icon, alignItems: 'center', justifyContent: 'center' },
  closeButton: { width: 40, height: 40, borderRadius: radii.icon, alignItems: 'center', justifyContent: 'center' },
  accountInfo: { paddingVertical: spacing.sm, borderBottomWidth: 1, borderBottomColor: colors.border, alignItems: 'flex-end', gap: 2 },
});
