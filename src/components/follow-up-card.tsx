import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import type { CareTask } from '@/types';
import { StatusBadge } from './status-badge';
import { AppText } from './ui/app-text';

export function FollowUpCard({ task, onPress }: { task: CareTask; onPress?: () => void }) {
  return (
    <Pressable
      disabled={!onPress}
      onPress={onPress}
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}>
      <View style={styles.content}>
        <View style={styles.top}>
          <StatusBadge status={task.status} />
          <AppText style={styles.title} variant="label">
            {task.title}
          </AppText>
        </View>
        <AppText color={colors.textSecondary} variant="caption">
          {task.detail}
        </AppText>
        {task.dueLabel ? <AppText color={colors.primary} variant="caption">الاستحقاق: {task.dueLabel}</AppText> : null}
      </View>
      <View style={[styles.check, task.status !== 'pending' && styles.checkDone]}>
        <Ionicons
          color={task.status !== 'pending' ? colors.white : colors.inkMuted}
          name={task.status !== 'pending' ? 'checkmark' : 'ellipse-outline'}
          size={21}
        />
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: colors.card,
    borderRadius: radii.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: spacing.lg,
  },
  content: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  top: { width: '100%', flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  title: { flex: 1, marginLeft: spacing.sm },
  check: {
    width: 38,
    height: 38,
    borderRadius: radii.md,
    backgroundColor: colors.background,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: colors.border,
  },
  checkDone: { backgroundColor: colors.success, borderColor: colors.success },
  pressed: { opacity: 0.75 },
});

