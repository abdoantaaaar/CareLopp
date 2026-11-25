import { StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import type { FollowUpStatus, TaskStatus } from '@/types';
import { taskStatusLabel } from '@/utils/format';
import { AppText } from './ui/app-text';

export function StatusBadge({ status }: { status: TaskStatus | FollowUpStatus }) {
  const map = {
    pending: { label: taskStatusLabel('pending'), background: colors.warningSoft, color: colors.warning },
    completed: { label: taskStatusLabel('completed'), background: colors.successSoft, color: colors.success },
    submitted: { label: taskStatusLabel('submitted'), background: colors.secondarySoft, color: colors.secondary },
    reviewed: { label: taskStatusLabel('reviewed'), background: colors.accentSoft, color: colors.primary },
    'on-track': { label: 'المتابعة منتظمة', background: colors.successSoft, color: colors.success },
    attention: { label: 'يحتاج متابعة', background: colors.warningSoft, color: colors.warning },
    complete: { label: 'مكتمل', background: colors.secondarySoft, color: colors.secondary },
  } as const;
  const item = map[status];
  return (
    <View style={[styles.badge, { backgroundColor: item.background }]}>
      <View style={[styles.dot, { backgroundColor: item.color }]} />
      <AppText color={item.color} style={styles.label} variant="caption">
        {item.label}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: 'flex-start',
    flexDirection: 'row-reverse',
    alignItems: 'center',
    gap: spacing.xs,
    paddingHorizontal: spacing.sm,
    paddingVertical: 5,
    borderRadius: radii.pill,
  },
  dot: { width: 6, height: 6, borderRadius: 3 },
  label: { lineHeight: 17 },
});

