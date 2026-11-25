import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps, ReactNode } from 'react';
import { StyleSheet, TextInput, View, type StyleProp, type TextInputProps, type ViewStyle } from 'react-native';

import { colors, radii, spacing } from '@/theme';
import { GlassSurface } from './glass-surface';

type GlassInputProps = TextInputProps & {
  containerStyle?: StyleProp<ViewStyle>;
  icon?: ComponentProps<typeof Ionicons>['name'];
  trailing?: ReactNode;
};

/** RTL-ready text field with a stable, readable glass-tinted surface. */
export function GlassInput({ containerStyle, icon, trailing, style, ...inputProps }: GlassInputProps) {
  return (
    <GlassSurface style={[styles.container, containerStyle]}>
      <View style={styles.row}>
        {icon ? <Ionicons color={colors.inkMuted} name={icon} size={20} /> : trailing}
        <TextInput
          placeholderTextColor={colors.inkMuted}
          {...inputProps}
          style={[styles.input, style]}
        />
        {icon ? trailing : null}
      </View>
    </GlassSurface>
  );
}

const styles = StyleSheet.create({
  container: {
    minHeight: 56,
    borderRadius: radii.md,
    backgroundColor: colors.inputSurface,
  },
  row: {
    minHeight: 56,
    flexDirection: 'row-reverse',
    alignItems: 'center',
    paddingHorizontal: spacing.md,
    gap: spacing.sm,
  },
  input: {
    flex: 1,
    minWidth: 0,
    minHeight: 54,
    color: colors.text,
    textAlign: 'right',
    writingDirection: 'rtl',
  },
});
