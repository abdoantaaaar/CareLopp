import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import type { Appointment, Patient } from '@/types';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

const statusLabels = { upcoming: 'قادم', waiting: 'في الانتظار', completed: 'اكتمل' };

export function AppointmentCard({
  appointment,
  patient,
  onPress,
}: {
  appointment: Appointment;
  patient?: Patient;
  onPress?: () => void;
}) {
  return (
    <Pressable accessibilityRole={onPress ? 'button' : undefined} disabled={!onPress} onPress={onPress}>
      <AppCard style={styles.card}>
      <View style={styles.timeBlock}>
        <AppText color={colors.primary} variant="label">
          {appointment.time}
        </AppText>
        <AppText color={colors.textSecondary} variant="caption">
          {statusLabels[appointment.status]}
        </AppText>
      </View>
      <View style={styles.divider} />
      <View style={styles.copy}>
        <AppText variant="label">{patient?.name ?? 'مريض جديد'}</AppText>
        <AppText color={colors.textSecondary} variant="caption">
          {appointment.type}
        </AppText>
      </View>
      <View style={styles.avatar}>
        <AppText color={colors.secondary} variant="label">
          {patient?.avatarInitials ?? 'ج'}
        </AppText>
      </View>
        {onPress ? <Ionicons color={colors.inkMuted} name="create-outline" size={18} /> : null}
      </AppCard>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  timeBlock: { minWidth: 62, alignItems: 'center' },
  divider: { width: 1, height: 42, backgroundColor: colors.border },
  copy: { flex: 1, alignItems: 'flex-end' },
  avatar: {
    width: 42,
    height: 42,
    borderRadius: radii.md,
    backgroundColor: colors.secondarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
});

