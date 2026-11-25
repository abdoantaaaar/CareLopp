import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

interface StatCardProps {
  label: string;
  value: number | string;
  icon: ComponentProps<typeof Ionicons>['name'];
  tone?: 'primary' | 'secondary' | 'warning';
}

export function StatCard({ label, value, icon, tone = 'primary' }: StatCardProps) {
  const palette = {
    primary: { color: colors.primary, soft: colors.accentSoft },
    secondary: { color: colors.secondary, soft: colors.secondarySoft },
    warning: { color: colors.warning, soft: colors.warningSoft },
  }[tone];
  return (
    <AppCard style={styles.card}>
      <View style={[styles.icon, { backgroundColor: palette.soft }]}>
        <Ionicons color={palette.color} name={icon} size={19} />
      </View>
      <AppText style={styles.value} variant="heading">
        {value}
      </AppText>
      <AppText color={colors.textSecondary} style={styles.label} variant="caption">
        {label}
      </AppText>
    </AppCard>
  );
}

const styles = StyleSheet.create({
  card: { flex: 1, minWidth: 96, padding: spacing.md, gap: spacing.xs },
  icon: {
    width: 34,
    height: 34,
    borderRadius: radii.sm,
    alignItems: 'center',
    justifyContent: 'center',
    alignSelf: 'flex-end',
  },
  value: { fontSize: 22, lineHeight: 29 },
  label: { minHeight: 38 },
});

