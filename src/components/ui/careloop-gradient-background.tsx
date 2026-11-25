import { StyleSheet, View } from 'react-native';

import { colors } from '@/theme';

export function CareLoopGradientBackground() {
  return <View pointerEvents="none" style={[StyleSheet.absoluteFill, { backgroundColor: colors.background }]} />;
}
