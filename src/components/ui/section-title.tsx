import { StyleSheet, View } from 'react-native';

import { colors } from '@/theme';
import { AppText } from './app-text';

export function SectionTitle({ title, action }: { title: string; action?: string }) {
  return (
    <View style={styles.row}>
      {action ? (
        <AppText color={colors.primary} variant="label">
          {action}
        </AppText>
      ) : (
        <View />
      )}
      <AppText variant="heading">{title}</AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
});

