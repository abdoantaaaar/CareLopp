import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AccessibilityInfo, AppState, StyleSheet, View } from 'react-native';
import Svg, { Defs, Ellipse, Path, RadialGradient, Stop } from 'react-native-svg';

import { advanceVoiceOrb, createVoiceOrbFrame } from '@/services/voice-orb-geometry';
import type { AssistantStatus } from '@/types';

export interface CareLoopVoiceOrbProps {
  state: AssistantStatus;
  size?: number;
  isCallActive?: boolean;
}

/** Immediate local SVG projection of an original animated 3D ribbon. No hosted player. */
export function CareLoopVoiceOrb({ state, size = 320 }: CareLoopVoiceOrbProps) {
  const gradientId = `orbGlow${useId().replace(/[^a-zA-Z0-9]/g, '')}`;
  const [phase, setPhase] = useState(0);
  const phaseRef = useRef(0);
  const [reduceMotion, setReduceMotion] = useState(false);
  const [visible, setVisible] = useState(AppState.currentState !== 'background' && AppState.currentState !== 'inactive');
  const faces = useMemo(() => createVoiceOrbFrame(phase), [phase]);

  useEffect(() => {
    let mounted = true;
    void AccessibilityInfo.isReduceMotionEnabled().then((value) => { if (mounted) setReduceMotion(value); }).catch(() => undefined);
    const motion = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduceMotion);
    const visibility = AppState.addEventListener('change', (value) => setVisible(value === 'active'));
    return () => { mounted = false; motion?.remove(); visibility?.remove(); };
  }, []);

  useEffect(() => {
    if (!visible || reduceMotion || state === 'listening') return;
    let frame = 0;
    let previous: number | null = null;
    let disposed = false;
    const tick = (timestamp: number) => {
      if (disposed) return;
      if (previous === null) previous = timestamp;
      const elapsed = timestamp - previous;
      // Bound SVG updates to 24fps to leave room for recording/socket work.
      if (elapsed >= 1000 / 24) {
        phaseRef.current = advanceVoiceOrb(phaseRef.current, elapsed, state);
        previous = timestamp;
        setPhase(phaseRef.current);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { disposed = true; cancelAnimationFrame(frame); };
  }, [reduceMotion, state, visible]);

  return (
    <View accessibilityLabel="المجسم الصوتي لـCareLoop" accessibilityRole="image" pointerEvents="none" style={[styles.stage, { height: Math.max(260, Math.min(size, 520)) }]} testID="careloop-local-orb">
      <Svg height="100%" viewBox="0 0 260 260" width="100%">
        <Defs>
          <RadialGradient cx="50%" cy="50%" id={gradientId} rx="50%" ry="50%">
            <Stop offset="0%" stopColor="#8EEFFF" stopOpacity={0.25} />
            <Stop offset="68%" stopColor="#C8F7FF" stopOpacity={0.12} />
            <Stop offset="100%" stopColor="#FFFFFF" stopOpacity={0} />
          </RadialGradient>
        </Defs>
        <Ellipse cx={130} cy={132} fill={`url(#${gradientId})`} rx={99} ry={99} />
        {faces.map((face) => <Path d={face.path} fill={face.color} fillOpacity={0.91} key={face.id} stroke={face.color} strokeLinejoin="round" strokeWidth={0.75} />)}
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { width: '100%', maxWidth: 640, alignItems: 'center', justifyContent: 'center', alignSelf: 'center', backgroundColor: '#FFFFFF' },
});
