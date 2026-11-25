import { router } from 'expo-router';

import { NotificationsCenter } from '@/components/notifications-center';

export default function DoctorNotificationsScreen() {
  return <NotificationsCenter onBack={() => router.replace('/doctor/(tabs)')} role="doctor" />;
}
