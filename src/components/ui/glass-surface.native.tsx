import type { PropsWithChildren } from 'react';
import { StyleSheet, View, type ViewProps } from 'react-native';

import { colors, radii, shadows } from '@/theme';

export type GlassTone = 'primary' | 'secondary' | 'elevated' | 'navy';
export interface GlassSurfaceProps extends PropsWithChildren<ViewProps> {
  tone?: GlassTone;
  /** Kept for compatibility with existing screens; surfaces are intentionally non-blurred. */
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
  return <View {...props} style={[styles.surface, { backgroundColor: toneColors[tone], borderColor: darkTone ? colors.darkBorder : colors.border }, style]}>{children}</View>;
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
