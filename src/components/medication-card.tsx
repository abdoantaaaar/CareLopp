import Ionicons from '@expo/vector-icons/Ionicons';
import { StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import type { Medication } from '@/types';
import { AppCard } from './ui/app-card';
import { AppText } from './ui/app-text';

export function MedicationCard({ medication }: { medication: Medication }) {
  return (
    <AppCard style={styles.card}>
      <View style={styles.copy}>
        <AppText variant="label">{medication.name}</AppText>
        {medication.strength ? <AppText color={colors.text} variant="caption">التركيز: {medication.strength}</AppText> : null}
        {medication.dose ? <AppText color={colors.text} variant="caption">الجرعة: {medication.dose}{medication.doseUnit ? ` ${medication.doseUnit}` : ''}</AppText> : null}
        {medication.quantity ? <AppText color={colors.textSecondary} variant="caption">الكمية: {medication.quantity}</AppText> : null}
        {medication.timing ? <AppText color={colors.primary} variant="caption">التكرار: {medication.timing}</AppText> : null}
        {medication.duration ? <AppText color={colors.textSecondary} variant="caption">المدة: {medication.duration}</AppText> : null}
        {medication.instructions ? <AppText color={colors.textSecondary} variant="caption">{medication.instructions}</AppText> : null}
        {!medication.dose && !medication.timing && !medication.instructions ? <AppText color={colors.warning} variant="caption">لم تُحدد تفاصيل استخدام إضافية في الوصفة المعتمدة.</AppText> : null}
      </View>
      <View style={styles.icon}>
        <Ionicons color={colors.secondary} name="medical-outline" size={21} />
      </View>
    </AppCard>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  copy: { flex: 1, alignItems: 'flex-end' },
  icon: {
    width: 42,
    height: 42,
    borderRadius: radii.md,
    backgroundColor: colors.secondarySoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
});

