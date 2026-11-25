import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';
import { colors, fonts } from '@/theme';
import { careLoopTabBarStyle } from '../../../components/ui/glass-tab-bar';

export default function ReceptionTabsLayout() {
  return <Tabs screenOptions={({ route }) => ({
    headerShown: false,
    tabBarActiveTintColor: colors.primary,
    tabBarInactiveTintColor: colors.tabInactive,
    tabBarLabelStyle: { fontFamily: fonts.semibold, fontSize: 12 },
    tabBarStyle: careLoopTabBarStyle,
    tabBarIcon: ({ color, focused, size }) => {
      const icon = route.name === 'patients'
        ? (focused ? 'people' : 'people-outline')
        : route.name === 'follow-ups'
          ? (focused ? 'calendar' : 'calendar-outline')
          : (focused ? 'home' : 'home-outline');
      return <Ionicons color={color as string} name={icon} size={size} />;
    },
  })}>
    <Tabs.Screen name="index" options={{ title: 'الرئيسية' }} />
    <Tabs.Screen name="patients" options={{ title: 'المرضى' }} />
    <Tabs.Screen name="follow-ups" options={{ title: 'المتابعات' }} />
  </Tabs>;
}
