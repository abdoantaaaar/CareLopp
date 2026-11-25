import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';

import { colors, fonts } from '@/theme';
import { careLoopTabBarStyle } from '../../../components/ui/glass-tab-bar';

const icons = {
  index: ['home-outline', 'home'] as const,
  prescriptions: ['document-text-outline', 'document-text'] as const,
  timeline: ['git-branch-outline', 'git-branch'] as const,
  notifications: ['notifications-outline', 'notifications'] as const,
};

export default function PatientTabsLayout() {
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
      <Tabs.Screen name="prescriptions" options={{ title: 'روشتاتي' }} />
      <Tabs.Screen name="timeline" options={{ title: 'متابعاتي' }} />
      <Tabs.Screen name="notifications" options={{ title: 'الإشعارات' }} />
    </Tabs>
  );
}

