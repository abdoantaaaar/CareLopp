import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';

import { colors, fonts } from '@/theme';
import { careLoopTabBarStyle } from '../../../components/ui/glass-tab-bar';

const icons = {
  index: ['home-outline', 'home'] as const,
  patients: ['people-outline', 'people'] as const,
};

export default function DoctorTabsLayout() {
  return (
    <Tabs
      screenOptions={({ route }) => ({
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.tabInactive,
        tabBarLabelStyle: { fontFamily: fonts.semibold, fontSize: 11, paddingBottom: 2 },
        tabBarStyle: careLoopTabBarStyle,
        tabBarIcon: ({ color, focused, size }) => {
          const pair = icons[route.name as keyof typeof icons] ?? icons.index;
          return <Ionicons color={color as string} name={focused ? pair[1] : pair[0]} size={size} />;
        },
      })}>
      <Tabs.Screen name="index" options={{ title: 'الرئيسية' }} />
      <Tabs.Screen name="patients" options={{ title: 'المرضى' }} />
      <Tabs.Screen name="notifications" options={{ href: null }} />
    </Tabs>
  );
}

