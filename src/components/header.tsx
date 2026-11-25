import { StyleSheet, View } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import { AppText } from './ui/app-text';
import { IconButton } from './ui/icon-button';

interface HeaderProps {
  eyebrow?: string;
  title: string;
  avatar: string;
  hasNotifications?: boolean;
  onNotifications?: () => void;
  onLogout?: () => void;
}

export function Header({ eyebrow, title, avatar, hasNotifications, onNotifications, onLogout }: HeaderProps) {
  return (
    <View style={styles.row}>
      <View style={styles.actions}>
        {onLogout ? <IconButton icon="log-out-outline" onPress={onLogout} /> : null}
        <IconButton badge={hasNotifications} icon="notifications-outline" onPress={onNotifications} />
      </View>
      <View style={styles.profile}>
        <View style={styles.copy}>
          {eyebrow ? (
            <AppText color={colors.textSecondary} variant="caption">
              {eyebrow}
            </AppText>
          ) : null}
          <AppText style={styles.title} variant="heading">
            {title}
          </AppText>
        </View>
        <View style={styles.avatar}>
          <AppText color={colors.primary} variant="label">
            {avatar}
          </AppText>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  actions: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  profile: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  copy: { alignItems: 'flex-end' },
  title: { lineHeight: 26 },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: radii.md,
    backgroundColor: colors.accentSoft,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: colors.border,
  },
});

