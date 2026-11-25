import { LinearGradient } from 'expo-linear-gradient';
import { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  cancelAnimation,
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { colors } from '@/theme';
import type { AssistantStatus } from '@/types';

export type AIOrbState = AssistantStatus;

interface AIOrbProps {
  state?: AIOrbState;
  size?: number;
  onPress?: () => void;
}

const stateAccent: Record<AIOrbState, string> = {
  idle: colors.assistantGlow,
  listening: colors.softCyan,
  processing: colors.primary,
  speaking: colors.assistantGlow,
  success: colors.success,
  error: colors.danger,
};

export function AIOrb({ state = 'idle', size = 152, onPress }: AIOrbProps) {
  const breathe = useSharedValue(1);
  const halo = useSharedValue(0.82);
  const rotate = useSharedValue(0);
  const shimmer = useSharedValue(0.35);

  useEffect(() => {
    cancelAnimation(breathe);
    cancelAnimation(halo);
    cancelAnimation(rotate);
    cancelAnimation(shimmer);

    if (state === 'success') {
      breathe.value = withSequence(
        withTiming(1.11, { duration: 240, easing: Easing.out(Easing.cubic) }),
        withTiming(1, { duration: 420, easing: Easing.inOut(Easing.cubic) }),
      );
    } else if (state === 'error') {
      breathe.value = withSequence(
        withTiming(0.96, { duration: 120 }),
        withTiming(1.04, { duration: 130 }),
        withTiming(1, { duration: 180 }),
      );
    } else {
      const duration = state === 'speaking' ? 720 : state === 'listening' ? 980 : 2600;
      const target = state === 'speaking' ? 1.075 : state === 'listening' ? 1.055 : 1.035;
      breathe.value = withRepeat(
        withTiming(target, { duration, easing: Easing.inOut(Easing.sin) }),
        -1,
        true,
      );
    }

    const haloDuration = state === 'speaking' || state === 'listening' ? 850 : 2100;
    halo.value = withRepeat(
      withTiming(state === 'processing' ? 1.14 : 1.07, {
        duration: haloDuration,
        easing: Easing.inOut(Easing.sin),
      }),
      -1,
      true,
    );
    shimmer.value = withRepeat(
      withTiming(state === 'idle' ? 0.58 : 0.9, {
        duration: haloDuration,
        easing: Easing.inOut(Easing.sin),
      }),
      -1,
      true,
    );
    rotate.value = withRepeat(
      withTiming(360, {
        duration: state === 'processing' ? 2800 : 9000,
        easing: Easing.linear,
      }),
      -1,
      false,
    );
  }, [breathe, halo, rotate, shimmer, state]);

  const orbStyle = useAnimatedStyle(() => ({
    transform: [{ scale: breathe.value }],
  }));
  const haloStyle = useAnimatedStyle(() => ({
    opacity: shimmer.value,
    transform: [{ scale: halo.value }],
  }));
  const ringStyle = useAnimatedStyle(() => ({
    transform: [{ rotate: `${rotate.value}deg` }],
  }));

  const accent = stateAccent[state];

  return (
    <Pressable
      accessibilityHint="ينقل التركيز إلى حقل كتابة الرسالة"
      accessibilityLabel="مساعد CareLoop"
      accessibilityRole="button"
      onPress={onPress}
      style={styles.pressable}>
      <View style={[styles.stage, { width: size + 58, height: size + 58 }]}>
        <Animated.View
          style={[
            styles.halo,
            {
              width: size + 34,
              height: size + 34,
              borderRadius: (size + 34) / 2,
              backgroundColor: accent,
            },
            haloStyle,
          ]}
        />
        <Animated.View
          style={[
            styles.ring,
            {
              width: size + 49,
              height: size + 49,
              borderRadius: (size + 49) / 2,
              borderColor: `${accent}80`,
            },
            ringStyle,
          ]}>
          <View style={[styles.ringNode, { backgroundColor: accent }]} />
        </Animated.View>
        <Animated.View
          style={[
            styles.orbShell,
            { width: size, height: size, borderRadius: size / 2, borderColor: `${accent}88` },
            orbStyle,
          ]}>
          <LinearGradient
            colors={[colors.softCyan, colors.white, colors.assistantGlow, colors.primary]}
            end={{ x: 0.88, y: 0.95 }}
            pointerEvents="none"
            start={{ x: 0.08, y: 0.05 }}
            style={StyleSheet.absoluteFill}
          />
          <Animated.View pointerEvents="none" style={[styles.innerGlow, { width: size * 0.74, height: size * 0.74, borderRadius: size, backgroundColor: '#FFFFFF' }, haloStyle]} />
          <View pointerEvents="none" style={[styles.specular, { width: size * 0.34, height: size * 0.16, borderRadius: size }]} />
          <View pointerEvents="none" style={[styles.lowerShadow, { width: size * 0.58, height: size * 0.22, borderRadius: size }]} />
          <LinearGradient
            colors={['rgba(255,255,255,0.78)', 'rgba(255,255,255,0.10)', 'rgba(0,23,76,0.48)']}
            pointerEvents="none"
            style={StyleSheet.absoluteFill}
          />
          <View style={[styles.stateLight, { backgroundColor: accent }]} />
        </Animated.View>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  pressable: { alignSelf: 'center' },
  stage: { alignItems: 'center', justifyContent: 'center' },
  halo: {
    position: 'absolute',
    opacity: 0.5,
    shadowColor: colors.assistantGlow,
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0.65,
    shadowRadius: 28,
    elevation: 6,
  },
  ring: {
    position: 'absolute',
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  ringNode: {
    position: 'absolute',
    width: 7,
    height: 7,
    borderRadius: 4,
    top: -4,
    left: '50%',
  },
  orbShell: {
    overflow: 'hidden',
    backgroundColor: colors.assistantDeep,
    borderWidth: 1,
    shadowColor: colors.assistantGlow,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.55,
    shadowRadius: 20,
    elevation: 9,
  },
  stateLight: {
    position: 'absolute',
    width: 7,
    height: 7,
    borderRadius: 4,
    bottom: 12,
    alignSelf: 'center',
    borderWidth: 1,
    borderColor: colors.white,
  },
  innerGlow: {
    position: 'absolute',
    top: '11%',
    left: '12%',
    opacity: 0.32,
    shadowColor: colors.softCyan,
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0.85,
    shadowRadius: 18,
  },
  specular: {
    position: 'absolute',
    top: '18%',
    left: '19%',
    backgroundColor: colors.white,
    opacity: 0.65,
    transform: [{ rotate: '-24deg' }],
  },
  lowerShadow: {
    position: 'absolute',
    right: '-3%',
    bottom: '14%',
    backgroundColor: colors.backgroundDeep,
    opacity: 0.28,
    transform: [{ rotate: '-18deg' }],
  },
});
