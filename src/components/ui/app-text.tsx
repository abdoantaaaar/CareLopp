import type { ComponentProps } from 'react';
import { StyleSheet, Text } from 'react-native';

import { colors, fonts, typography } from '@/theme';

type TextProps = ComponentProps<typeof Text> & {
  variant?: 'body' | 'caption' | 'title' | 'heading' | 'label' | 'hero' | 'status' | 'button';
  color?: string;
};

export function AppText({ variant = 'body', color = colors.text, style, ...props }: TextProps) {
  return <Text {...props} style={[styles.base, styles[variant], { color }, style]} />;
}

const styles = StyleSheet.create({
  base: {
    fontFamily: fonts.regular,
    textAlign: 'right',
    writingDirection: 'rtl',
  },
  body: { fontSize: 16, lineHeight: 26 },
  caption: { fontSize: 13, lineHeight: 20 },
  title: { fontFamily: fonts.bold, ...typography.pageTitle },
  heading: { fontFamily: fonts.bold, ...typography.sectionHeading },
  label: { fontFamily: fonts.semibold, ...typography.cardHeading },
  hero: { fontFamily: fonts.bold, ...typography.hero },
  status: { fontFamily: fonts.semibold, ...typography.status },
  button: { fontFamily: fonts.semibold, ...typography.button },
});

