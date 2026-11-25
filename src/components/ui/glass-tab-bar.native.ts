import type { ViewStyle } from 'react-native';

import { colors, shadows } from '@/theme';

/** Opaque white navigation bar shared by each role. */
export const careLoopTabBarStyle: ViewStyle = {
  height: 76,
  paddingTop: 8,
  paddingBottom: 7,
  backgroundColor: colors.card,
  borderTopColor: colors.border,
  borderTopWidth: 1,
  shadowColor: colors.backgroundDeep,
  shadowOffset: { width: 0, height: -2 },
  shadowOpacity: 0.05,
  shadowRadius: 8,
  elevation: shadows.card.elevation,
};
