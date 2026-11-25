import type { PropsWithChildren } from 'react';
import { StyleSheet, type ViewProps } from 'react-native';

import { spacing } from '@/theme';
import { GlassSurface, type GlassTone } from './glass-surface';

type AppCardProps = PropsWithChildren<ViewProps> & {
  padded?: boolean;
  tone?: GlassTone;
  blur?: boolean;
};

export function AppCard({ children, padded = true, tone = 'primary', blur = false, style, ...props }: AppCardProps) {
  return (
    <GlassSurface {...props} blur={blur} tone={tone} style={[styles.card, padded && styles.padded, style]}>
      {children}
    </GlassSurface>
  );
}

const styles = StyleSheet.create({
  card: {
    maxWidth: '100%',
    minWidth: 0,
  },
  padded: { padding: spacing.lg },
});

