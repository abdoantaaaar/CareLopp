import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { useEffect, useRef } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { useDemo } from '@/state/demo-context';
import { colors, radii, spacing } from '@/theme';
import type { AppNotification, UserRole } from '@/types';
import { formatArabicDate } from '@/utils/format';
import { AppText } from './ui/app-text';
import { IconButton } from './ui/icon-button';
import { Screen } from './ui/screen';

const iconMap: Record<AppNotification['kind'], ComponentProps<typeof Ionicons>['name']> = {
  document: 'document-text-outline',
  task: 'checkmark-circle-outline',
  appointment: 'calendar-outline',
  plan: 'clipboard-outline',
  follow_up: 'call-outline',
};

export function NotificationsCenter({ role, onBack }: { role: UserRole; onBack: () => void }) {
  const { state, markNotificationRead, refreshState } = useDemo();
  const refreshed = useRef(false);
  useEffect(() => {
    if (refreshed.current) return;
    refreshed.current = true;
    void refreshState().catch(() => undefined);
  }, [refreshState]);
  const notifications = state.notifications.filter((item) => item.role === role);
  return (
    <Screen>
      <View style={styles.header}>
        <IconButton icon="arrow-back" onPress={onBack} />
        <View style={styles.heading}>
          <AppText variant="title">الإشعارات</AppText>
          <AppText color={colors.textSecondary}>
            {notifications.filter((item) => !item.read).length} إشعارات غير مقروءة
          </AppText>
        </View>
      </View>
      <View style={styles.list}>
        {notifications.map((notification) => (
          <Pressable
            key={notification.id}
            onPress={() => markNotificationRead(notification.id)}
            style={[styles.item, !notification.read && styles.unread]}>
            <View style={styles.copy}>
              <View style={styles.titleRow}>
                {!notification.read ? <View style={styles.dot} /> : null}
                <AppText variant="label">{notification.title}</AppText>
              </View>
              <AppText color={colors.textSecondary}>{notification.body}</AppText>
              <AppText color={colors.inkMuted} variant="caption">
                {formatArabicDate(notification.createdAt, true)}
              </AppText>
            </View>
            <View style={styles.icon}>
              <Ionicons color={colors.primary} name={iconMap[notification.kind]} size={21} />
            </View>
          </Pressable>
        ))}
      </View>
      <View style={styles.demoNote}>
        <AppText color={colors.secondary} variant="caption">
          هذه إشعارات داخل التطبيق للعرض فقط. لم يتم إعداد إشعارات Push بعد.
        </AppText>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  heading: { alignItems: 'flex-end' },
  list: { gap: spacing.md },
  item: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    padding: spacing.lg,
    backgroundColor: colors.card,
    borderRadius: radii.lg,
    borderWidth: 1,
    borderColor: colors.border,
  },
  unread: { backgroundColor: colors.accentSoft, borderColor: colors.border },
  copy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: colors.primary },
  icon: {
    width: 42,
    height: 42,
    borderRadius: radii.md,
    backgroundColor: colors.accentSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  demoNote: { padding: spacing.md, borderRadius: radii.md, backgroundColor: colors.secondarySoft },
});

