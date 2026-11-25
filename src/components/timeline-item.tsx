import { StyleSheet, View } from 'react-native';

import { colors, spacing } from '@/theme';
import { AppText } from './ui/app-text';

export function TimelineItem({
  title,
  subtitle,
  body,
  last,
}: {
  title: string;
  subtitle: string;
  body?: string;
  last?: boolean;
}) {
  return (
    <View style={styles.row}>
      <View style={styles.copy}>
        <AppText variant="label">{title}</AppText>
        <AppText color={colors.textSecondary} variant="caption">
          {subtitle}
        </AppText>
        {body ? (
          <AppText color={colors.textSecondary} style={styles.body} variant="body">
            {body}
          </AppText>
        ) : null}
      </View>
      <View style={styles.track}>
        <View style={styles.dot} />
        {!last ? <View style={styles.line} /> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: spacing.md, minHeight: 90 },
  copy: { flex: 1, alignItems: 'flex-end', paddingBottom: spacing.lg },
  body: { marginTop: spacing.xs },
  track: { width: 18, alignItems: 'center' },
  dot: {
    width: 13,
    height: 13,
    borderRadius: 7,
    backgroundColor: colors.primary,
    borderWidth: 3,
    borderColor: colors.accentSoft,
  },
  line: { flex: 1, width: 1, backgroundColor: colors.border, marginVertical: 3 },
});

