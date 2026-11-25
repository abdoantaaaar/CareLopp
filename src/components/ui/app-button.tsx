import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  type StyleProp,
  type ViewStyle,
} from 'react-native';

import { colors, fonts, radii, spacing } from '@/theme';
import { AppText } from './app-text';

interface AppButtonProps {
  title: string;
  onPress?: () => void;
  variant?: 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost';
  icon?: ComponentProps<typeof Ionicons>['name'];
  loading?: boolean;
  disabled?: boolean;
  compact?: boolean;
  style?: StyleProp<ViewStyle>;
}

export function AppButton({
  title,
  onPress,
  variant = 'primary',
  icon,
  loading,
  disabled,
  compact,
  style,
}: AppButtonProps) {
  const foreground =
    variant === 'primary' || variant === 'danger'
      ? colors.white
      : variant === 'secondary' || variant === 'outline'
        ? colors.text
        : colors.textSecondary;

  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled || loading}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        styles[variant],
        compact && styles.compact,
        (disabled || loading) && styles.disabled,
        pressed && styles.pressed,
        style,
      ]}>
      {loading ? (
        <ActivityIndicator color={foreground} />
      ) : (
        <>
          {icon ? <Ionicons color={foreground} name={icon} size={18} /> : null}
          <AppText
            style={[styles.title, { color: foreground }]}
            variant="button">
            {title}
          </AppText>
        </>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    maxWidth: '100%',
    minWidth: 0,
    minHeight: 52,
    borderRadius: radii.button,
    paddingHorizontal: spacing.xl,
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row-reverse',
    gap: spacing.sm,
  },
  title: { flexShrink: 1, minWidth: 0, textAlign: 'center', fontFamily: fonts.semibold },
  primary: { backgroundColor: colors.primary, borderWidth: 1, borderColor: colors.primaryDark, shadowColor: colors.primaryDark, shadowOpacity: 0.12, shadowRadius: 8, shadowOffset: { width: 0, height: 3 }, elevation: 2 },
  secondary: { backgroundColor: colors.white, borderWidth: 1, borderColor: colors.primary },
  danger: { backgroundColor: colors.danger, borderWidth: 1, borderColor: colors.danger },
  outline: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.primary },
  ghost: { backgroundColor: 'transparent', borderWidth: 1, borderColor: 'transparent' },
  compact: { minHeight: 48, paddingHorizontal: spacing.lg },
  disabled: { opacity: 0.55 },
  pressed: { opacity: 0.82, transform: [{ scale: 0.985 }] },
});

