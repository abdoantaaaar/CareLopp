import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type ReceptionPatient } from '@/services/api-client';
import { colors, fonts, radii, spacing } from '@/theme';

export default function ReceptionPatientsScreen() {
  const [query, setQuery] = useState(''); const [patients, setPatients] = useState<ReceptionPatient[]>([]); const [loading, setLoading] = useState(false);
  useEffect(() => { const timer = setTimeout(() => { setLoading(true); void authTokenStore.get().then((token) => token ? apiClient.receptionPatients(token, query) : []).then(setPatients).finally(() => setLoading(false)); }, 250); return () => clearTimeout(timer); }, [query]);
  return <Screen><View style={styles.heading}><AppText variant="title">المرضى</AppText><AppText color={colors.textSecondary}>ابحث بالاسم أو الهاتف أو رقم الملف</AppText></View><View style={styles.search}><TextInput onChangeText={setQuery} placeholder="ابحث عن مريض…" placeholderTextColor={colors.inkMuted} style={styles.input} value={query} /><Ionicons color={colors.inkMuted} name="search-outline" size={21} /></View><View style={styles.list}>{patients.map((patient) => <Pressable key={patient.id} onPress={() => router.push({ pathname: '/reception/patient/[id]', params: { id: patient.id } })}><AppCard style={styles.patient}><View style={styles.info}><AppText variant="label">{patient.full_name}</AppText><AppText color={colors.textSecondary} variant="caption">ملف {patient.file_id} · {patient.prescription_count} روشتة</AppText><AppText color={patient.account_status === 'active' ? colors.success : colors.warning} variant="caption">{patient.account_status === 'active' ? 'الحساب مفعّل' : 'الحساب غير مفعّل'}</AppText></View><View style={styles.avatar}><AppText color={colors.primary} variant="heading">{patient.full_name.slice(0, 1)}</AppText></View></AppCard></Pressable>)}{!loading && !patients.length ? <AppCard style={styles.empty}><AppText color={colors.textSecondary}>لا توجد نتائج.</AppText></AppCard> : null}</View></Screen>;
}
const styles = StyleSheet.create({ heading: { alignItems: 'flex-end' }, search: { minHeight: 56, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, borderRadius: radii.md, paddingHorizontal: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.sm }, input: { flex: 1, color: colors.text, fontFamily: fonts.regular, textAlign: 'right' }, list: { gap: spacing.md }, patient: { flexDirection: 'row', alignItems: 'center', gap: spacing.md }, info: { flex: 1, alignItems: 'flex-end' }, avatar: { width: 52, height: 52, borderRadius: 19, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' }, empty: { alignItems: 'center' } });
