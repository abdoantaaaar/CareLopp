import { IBMPlexSansArabic_400Regular } from '@expo-google-fonts/ibm-plex-sans-arabic/400Regular';
import { IBMPlexSansArabic_500Medium } from '@expo-google-fonts/ibm-plex-sans-arabic/500Medium';
import { IBMPlexSansArabic_600SemiBold } from '@expo-google-fonts/ibm-plex-sans-arabic/600SemiBold';
import { IBMPlexSansArabic_700Bold } from '@expo-google-fonts/ibm-plex-sans-arabic/700Bold';
import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useCallback, useState } from 'react';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { StyleSheet, View } from 'react-native';

import { CareLoopGradientBackground } from '@/components/ui/careloop-gradient-background';
import { LaunchSplash } from '@/components/launch-splash';
import { DemoProvider, useDemo } from '@/state/demo-context';
import { colors } from '@/theme';

void SplashScreen.preventAutoHideAsync().catch(() => undefined);

function hideNativeSplash() {
  void SplashScreen.hideAsync().catch(() => undefined);
}

export default function RootLayout() {
  const [loaded, error] = useFonts({
    IBMPlexSansArabic_400Regular,
    IBMPlexSansArabic_500Medium,
    IBMPlexSansArabic_600SemiBold,
    IBMPlexSansArabic_700Bold,
  });

  return (
    <GestureHandlerRootView style={{ flex: 1, backgroundColor: colors.background }}>
      <DemoProvider>
        <AppNavigator fontsReady={loaded || Boolean(error)} />
      </DemoProvider>
    </GestureHandlerRootView>
  );
}

function AppNavigator({ fontsReady }: { fontsReady: boolean }) {
  const { state, hydrated } = useDemo();
  const [splashDone, setSplashDone] = useState(false);
  const finishSplash = useCallback(() => setSplashDone(true), []);
  const ready = hydrated && fontsReady;

  return (
    <View style={styles.navigator}>
      <CareLoopGradientBackground />
      <StatusBar style="dark" />
      {ready ? <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: 'transparent' } }}>
        <Stack.Protected guard={!state.activeRole}>
          <Stack.Screen name="index" />
          <Stack.Screen name="auth" />
        </Stack.Protected>
        <Stack.Protected guard={state.activeRole === 'doctor'}>
          <Stack.Screen name="doctor" />
        </Stack.Protected>
        <Stack.Protected guard={state.activeRole === 'patient'}>
          <Stack.Screen name="patient" />
        </Stack.Protected>
        <Stack.Protected guard={state.activeRole === 'receptionist'}>
          <Stack.Screen name="reception" />
        </Stack.Protected>
      </Stack> : null}
      {!splashDone ? <LaunchSplash fontsReady={fontsReady} onFinish={finishSplash} onLayout={hideNativeSplash} ready={ready} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({ navigator: { flex: 1, backgroundColor: colors.background } });
