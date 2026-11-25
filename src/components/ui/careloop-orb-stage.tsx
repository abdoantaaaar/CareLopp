import type { PropsWithChildren } from 'react';
import { StyleSheet, View } from 'react-native';

import type { AIOrbState } from '../ai-orb';

const stateLabels: Record<AIOrbState, string> = {
  idle: 'جاهز',
  listening: 'يستمع',
  processing: 'يفكر',
  speaking: 'يتحدث',
  success: 'اكتمل',
  error: 'تعذر الاتصال',
};

export interface CareLoopOrbStageProps extends PropsWithChildren {
  state: AIOrbState;
  fill?: boolean;
}

/** Layout only: no visible card or border around the local visual. */
export function CareLoopOrbStage({ state, children, fill = false }: CareLoopOrbStageProps) {
  return (
    <View accessibilityLabel={`منطقة المساعد الصوتي: ${stateLabels[state]}`} style={[styles.frame, fill && styles.fill]}>
      <View style={styles.stage}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flexGrow: 1, flexBasis: 0, justifyContent: 'center' },
  frame: {
    width: '100%',
    maxWidth: 640,
    minHeight: 244,
    alignSelf: 'center',
  },
  stage: {
    flex: 1,
    minHeight: 226,
    alignItems: 'center',
    justifyContent: 'center',
    width: '100%',
  },
});
