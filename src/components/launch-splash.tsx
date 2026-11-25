import { useEffect, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, Platform, StyleSheet, Text, View } from 'react-native';

import { colors, fonts, spacing } from '@/theme';

interface LaunchSplashProps {
  ready: boolean;
  fontsReady: boolean;
  onFinish: () => void;
  onLayout: () => void;
}

/** A short app-rendered launch transition shared by native and web. */
export function LaunchSplash({ ready, fontsReady, onFinish, onLayout }: LaunchSplashProps) {
  const [reduceMotion, setReduceMotion] = useState(false);
  const [startedAt] = useState(() => Date.now());
  const [opacity] = useState(() => new Animated.Value(1));
  const [progress] = useState(() => new Animated.Value(0));
  const nativeDriver = Platform.OS !== 'web';

  useEffect(() => {
    let active = true;
    void AccessibilityInfo.isReduceMotionEnabled().then((enabled) => {
      if (active) setReduceMotion(enabled);
    }).catch(() => undefined);
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduceMotion);
    return () => { active = false; subscription.remove(); };
  }, []);

  useEffect(() => {
    if (reduceMotion) {
      progress.setValue(1);
      return;
    }
    const animation = Animated.loop(Animated.sequence([
      Animated.timing(progress, { toValue: 1, duration: 900, easing: Easing.inOut(Easing.quad), useNativeDriver: nativeDriver }),
      Animated.timing(progress, { toValue: 0, duration: 900, easing: Easing.inOut(Easing.quad), useNativeDriver: nativeDriver }),
    ]));
    animation.start();
    return () => animation.stop();
  }, [nativeDriver, progress, reduceMotion]);

  useEffect(() => {
    if (!ready) return;
    const transition = Animated.timing(opacity, { toValue: 0, duration: reduceMotion ? 0 : 220, useNativeDriver: nativeDriver });
    const timer = setTimeout(() => {
      transition.start(({ finished }) => { if (finished) onFinish(); });
    }, reduceMotion ? 0 : Math.max(0, 650 - (Date.now() - startedAt)));
    return () => { clearTimeout(timer); transition.stop(); };
  }, [nativeDriver, onFinish, opacity, ready, reduceMotion, startedAt]);

  return (
    <Animated.View accessibilityLabel="جاري فتح CareLoop" accessibilityViewIsModal onLayout={onLayout} style={[styles.splash, { opacity }]}>
      <View style={styles.identity}>
        <Text style={[styles.wordmark, fontsReady && styles.loadedFont]}>CareLoop</Text>
        <View accessible={false} style={styles.track}>
          <Animated.View style={[styles.indicator, { opacity: progress.interpolate({ inputRange: [0, 1], outputRange: [0.45, 1] }), transform: [{ scaleX: progress.interpolate({ inputRange: [0, 1], outputRange: [0.35, 1] }) }] }]} />
        </View>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  splash: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, zIndex: 10, backgroundColor: colors.background, alignItems: 'center', justifyContent: 'center' },
  identity: { alignItems: 'center', gap: spacing.lg },
  wordmark: { color: colors.backgroundDeep, fontSize: 36, fontWeight: '600', letterSpacing: -1, writingDirection: 'ltr' },
  loadedFont: { fontFamily: fonts.semibold, fontWeight: 'normal' },
  track: { width: 112, height: 3, backgroundColor: colors.border, borderRadius: 2, overflow: 'hidden' },
  indicator: { width: '100%', height: '100%', backgroundColor: colors.primary, borderRadius: 2 },
});
