import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import type { Patient } from '@/types';
import { formatArabicDate } from '@/utils/format';
import { StatusBadge } from './status-badge';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

export function PatientCard({ patient, onPress }: { patient: Patient; onPress: () => void }) {
  return (
    <Pressable onPress={onPress}>
      <AppCard style={styles.card}>
        <Ionicons color={colors.inkMuted} name="chevron-back" size={18} />
        <View style={styles.content}>
          <View style={styles.topRow}>
            <StatusBadge status={patient.followUpStatus} />
            <View style={styles.nameBlock}>
              <AppText variant="label">{patient.name}</AppText>
              <AppText color={colors.textSecondary} variant="caption">
                {patient.age ? `${patient.age} سنة` : 'العمر غير مسجل'} · {patient.accountStatus === 'active' ? 'حساب مفعّل' : 'ملف طبي بدون حساب'}
              </AppText>
            </View>
            <View style={styles.avatar}>
              <AppText color={colors.primary} variant="label">
                {patient.avatarInitials}
              </AppText>
            </View>
          </View>
          <View style={styles.divider} />
          <AppText color={colors.textSecondary} variant="caption">
            آخر زيارة: {formatArabicDate(patient.lastVisitDate)}
          </AppText>
        </View>
      </AppCard>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  content: { flex: 1, gap: spacing.sm },
  topRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  nameBlock: { flex: 1, alignItems: 'flex-end' },
  avatar: {
    width: 45,
    height: 45,
    borderRadius: radii.md,
    backgroundColor: colors.accentSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  divider: { height: 1, backgroundColor: colors.border },
});

