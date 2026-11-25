import { router } from 'expo-router';

import { NotificationsCenter } from '@/components/notifications-center';

export default function PatientNotificationsScreen() {
  return <NotificationsCenter onBack={() => router.replace('/patient/(tabs)')} role="patient" />;
}
