import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { colors, radii } from '@/theme';

interface IconButtonProps {
  icon: ComponentProps<typeof Ionicons>['name'];
  onPress?: () => void;
  badge?: boolean;
  inverted?: boolean;
}

export function IconButton({ icon, onPress, badge, inverted }: IconButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        inverted && styles.inverted,
        pressed && styles.pressed,
      ]}>
      <Ionicons color={inverted ? colors.white : colors.text} name={icon} size={21} />
      {badge ? <View style={styles.badge} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: 48,
    height: 48,
    borderRadius: radii.icon,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  inverted: { backgroundColor: colors.navySurface, borderColor: colors.darkBorder },
  pressed: { opacity: 0.78, transform: [{ scale: 0.97 }] },
  badge: {
    position: 'absolute',
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.danger,
    top: 8,
    right: 8,
    borderWidth: 1.5,
    borderColor: colors.white,
  },
});

