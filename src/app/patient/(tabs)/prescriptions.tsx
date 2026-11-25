import Ionicons from '@expo/vector-icons/Ionicons';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { PrescriptionCard } from '@/components/prescription-card';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { useDemo } from '@/state/demo-context';
import { colors, radii, spacing } from '@/theme';

export default function PatientPrescriptionsScreen() {
  const { state, hydrated } = useDemo();

  return (
    <Screen>
      <View style={styles.heading}>
        <View style={styles.headingIcon}><Ionicons color={colors.primary} name="document-text-outline" size={23} /></View>
        <View style={styles.headingCopy}>
          <AppText variant="title">روشتاتي</AppText>
          <AppText color={colors.textSecondary}>روشتاتك المحفوظة بشكل آمن في حسابك.</AppText>
        </View>
      </View>
      {!hydrated ? <AppCard style={styles.stateCard}><ActivityIndicator color={colors.primary} /><AppText color={colors.textSecondary}>بنحمّل روشتاتك…</AppText></AppCard> : null}
      {hydrated ? <View style={styles.list}>
        {state.prescriptions.map((item) => <PrescriptionCard key={item.id} prescription={item} />)}
        {!state.prescriptions.length ? <AppCard style={styles.empty}>
          <View style={styles.emptyIcon}><Ionicons color={colors.primary} name="document-outline" size={25} /></View>
          <AppText variant="label">مفيش روشتات محفوظة لسه</AppText>
          <AppText color={colors.textSecondary} style={styles.center}>لما الدكتور يضيف روشتة لحسابك، هتلاقيها هنا.</AppText>
        </AppCard> : null}
      </View> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  heading: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  headingIcon: { width: 48, height: 48, borderRadius: radii.md, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  headingCopy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  list: { gap: spacing.md },
  stateCard: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
  empty: { alignItems: 'center', gap: spacing.sm, paddingVertical: spacing.xxl },
  emptyIcon: { width: 48, height: 48, borderRadius: radii.md, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  center: { textAlign: 'center' },
});
