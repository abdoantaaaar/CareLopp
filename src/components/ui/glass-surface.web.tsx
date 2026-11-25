import type { PropsWithChildren } from 'react';
import { StyleSheet, View, type ViewProps, type StyleProp, type ViewStyle } from 'react-native';

import { colors, radii, shadows } from '@/theme';
import type { GlassTone } from './glass-surface.native';

export interface GlassSurfaceProps extends PropsWithChildren<ViewProps> {
  tone?: GlassTone;
  blur?: boolean;
}

const toneColors: Record<GlassTone, string> = {
  primary: colors.card,
  secondary: colors.secondaryLight,
  elevated: colors.navySurface,
  navy: colors.backgroundDeep,
};

export function GlassSurface({ children, style, tone = 'primary', blur = false, ...props }: GlassSurfaceProps) {
  void blur;
  const darkTone = tone === 'navy' || tone === 'elevated';
  const surfaceStyle: StyleProp<ViewStyle> = [styles.surface, { backgroundColor: toneColors[tone], borderColor: darkTone ? colors.darkBorder : colors.border }, style];
  return <View {...props} style={surfaceStyle}>{children}</View>;
}

const styles = StyleSheet.create({
  surface: {
    overflow: 'hidden',
    borderRadius: radii.lg,
    borderWidth: 1,
    borderColor: colors.border,
    ...shadows.card,
  },
});
