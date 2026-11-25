import Ionicons from '@expo/vector-icons/Ionicons';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { IconButton } from '@/components/ui/icon-button';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type ReceptionPatient, type WorkflowDoctor, type WorkflowVisit } from '@/services/api-client';
import { colors, fonts, radii, spacing } from '@/theme';

export default function NewVisitScreen() {
  const params = useLocalSearchParams<{ patientId?: string }>();
  const [patients, setPatients] = useState<ReceptionPatient[]>([]);
  const [doctors, setDoctors] = useState<WorkflowDoctor[]>([]);
  const [selectedPatient, setSelectedPatient] = useState<ReceptionPatient | null>(null);
  const [patientQuery, setPatientQuery] = useState('');
  const [name, setName] = useState(''); const [phone, setPhone] = useState(''); const [age, setAge] = useState('');
  const [doctorId, setDoctorId] = useState(''); const [specialty, setSpecialty] = useState('');
  const [complaint, setComplaint] = useState(''); const [visitDate, setVisitDate] = useState(new Date().toISOString().slice(0, 10));
  const [saving, setSaving] = useState(false); const [error, setError] = useState(''); const [created, setCreated] = useState<WorkflowVisit | null>(null);

  useEffect(() => {
    void authTokenStore.get().then(async (token) => {
      if (!token) return;
      const [doctorItems, patientItems] = await Promise.all([apiClient.workflowDoctors(token), apiClient.receptionPatients(token, '')]);
      setDoctors(doctorItems); setPatients(patientItems);
      if (doctorItems[0]) { setDoctorId(doctorItems[0].id); setSpecialty(doctorItems[0].specialty ?? ''); }
      if (params.patientId) setSelectedPatient(patientItems.find((item) => item.id === params.patientId) ?? null);
    }).catch((reason) => setError(reason instanceof Error ? reason.message : 'تعذر تحميل بيانات العيادة.'));
  }, [params.patientId]);

  const filteredPatients = useMemo(() => {
    const value = patientQuery.trim();
    return value ? patients.filter((item) => item.full_name.includes(value) || (item.phone ?? '').includes(value) || item.file_id.includes(value.toUpperCase())).slice(0, 6) : [];
  }, [patientQuery, patients]);

  const chooseDoctor = (doctor: WorkflowDoctor) => { setDoctorId(doctor.id); setSpecialty(doctor.specialty ?? ''); };
  const save = async () => {
    if (!selectedPatient && name.trim().length < 2) return setError('اختر ملف مريض موجود أو اكتب اسم المريض الجديد.');
    if (!doctorId) return setError('اختر الطبيب المسؤول.');
    if (complaint.trim().length < 2) return setError('اكتب سبب الزيارة كما قاله المريض.');
    setSaving(true); setError('');
    try {
      const token = await authTokenStore.get(); if (!token) throw new Error('انتهت جلسة الدخول.');
      const parsedDate = new Date(`${visitDate}T09:00:00+02:00`);
      if (Number.isNaN(parsedDate.getTime())) throw new Error('تاريخ الزيارة غير صحيح. استخدم YYYY-MM-DD.');
      const result = await apiClient.createWorkflowVisit(token, {
        patientId: selectedPatient?.id,
        patientFullName: selectedPatient ? undefined : name.trim(),
        patientPhone: selectedPatient ? undefined : phone.trim() || undefined,
        patientAge: selectedPatient || !age ? undefined : Number(age),
        doctorId, specialty: specialty.trim() || undefined,
        chiefComplaint: complaint.trim(), visitDate: parsedDate.toISOString(),
      });
      setCreated(result);
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'تعذر إنشاء الزيارة.'); }
    finally { setSaving(false); }
  };

  if (created) return <Screen><View style={styles.top}><IconButton icon="close" onPress={() => router.replace('/reception')} /><AppText variant="title">تم تسجيل الزيارة</AppText></View><AppCard style={styles.success}><View style={styles.successIcon}><Ionicons color={colors.success} name="checkmark" size={35} /></View><AppText variant="heading">{created.patient_name}</AppText><AppText color={colors.textSecondary}>تمت إضافته إلى قائمة الانتظار لدى {created.doctor_name}.</AppText><AppText color={colors.textSecondary}>سبب الزيارة: {created.chief_complaint}</AppText></AppCard><AppButton icon="document-text-outline" onPress={() => router.replace({ pathname: '/reception/prescription/new', params: { patientId: created.patient_id, visitId: created.id, doctorId: created.doctor_id } })} title="إضافة روشتة لهذه الزيارة" /><AppButton onPress={() => router.replace('/reception')} title="العودة للرئيسية" variant="outline" /></Screen>;

  return <Screen><View style={styles.top}><IconButton icon="arrow-back" onPress={() => router.back()} /><View style={styles.heading}><AppText variant="title">تسجيل زيارة جديدة</AppText><AppText color={colors.textSecondary}>بيانات سريعة يذكرها المريض للاستقبال</AppText></View></View>
    <AppCard style={styles.form}><AppText variant="heading">المريض</AppText><View style={styles.search}><TextInput onChangeText={setPatientQuery} placeholder="ابحث بالاسم أو الهاتف أو رقم الملف" placeholderTextColor={colors.inkMuted} style={styles.input} value={patientQuery} /><Ionicons color={colors.inkMuted} name="search-outline" size={20} /></View>{filteredPatients.map((patient) => <Pressable key={patient.id} onPress={() => { setSelectedPatient(patient); setPatientQuery(patient.full_name); }} style={[styles.choice, selectedPatient?.id === patient.id && styles.selected]}><View style={styles.choiceCopy}><AppText variant="label">{patient.full_name}</AppText><AppText color={colors.textSecondary} variant="caption">{patient.phone || 'بدون هاتف'} · ملف {patient.file_id}</AppText></View><Ionicons color={colors.primary} name={selectedPatient?.id === patient.id ? 'checkmark-circle' : 'ellipse-outline'} size={22} /></Pressable>)}
      {!selectedPatient ? <View style={styles.newPatient}><AppText variant="label">مريض جديد</AppText><TextInput onChangeText={setName} placeholder="الاسم الكامل" placeholderTextColor={colors.inkMuted} style={styles.field} value={name} /><View style={styles.row}><TextInput keyboardType="number-pad" onChangeText={setAge} placeholder="العمر" placeholderTextColor={colors.inkMuted} style={[styles.field, styles.flex]} value={age} /><TextInput keyboardType="phone-pad" onChangeText={setPhone} placeholder="الهاتف (اختياري)" placeholderTextColor={colors.inkMuted} style={[styles.field, styles.flex]} value={phone} /></View></View> : <AppButton onPress={() => { setSelectedPatient(null); setPatientQuery(''); }} title="اختيار مريض آخر" variant="ghost" />}
    </AppCard>
    <AppCard style={styles.form}><AppText variant="heading">بيانات الزيارة</AppText><View style={styles.doctors}>{doctors.map((doctor) => <Pressable key={doctor.id} onPress={() => chooseDoctor(doctor)} style={[styles.doctor, doctorId === doctor.id && styles.selected]}><AppText variant="label">{doctor.name}</AppText><AppText color={colors.textSecondary} variant="caption">{doctor.specialty || 'تخصص غير مسجل'}</AppText></Pressable>)}</View><TextInput onChangeText={setSpecialty} placeholder="التخصص" placeholderTextColor={colors.inkMuted} style={styles.field} value={specialty} /><TextInput multiline numberOfLines={3} onChangeText={setComplaint} placeholder="سبب الزيارة كما ذكره المريض" placeholderTextColor={colors.inkMuted} style={[styles.field, styles.complaint]} value={complaint} /><TextInput onChangeText={setVisitDate} placeholder="YYYY-MM-DD" placeholderTextColor={colors.inkMuted} style={styles.field} value={visitDate} /><View style={styles.source}><Ionicons color={colors.primary} name="information-circle-outline" size={19} /><AppText color={colors.textSecondary} style={styles.flex} variant="caption">هذا سبب زيارة منقول عن المريض وليس تشخيصًا طبيًا.</AppText></View></AppCard>
    {error ? <AppCard style={styles.error}><AppText color={colors.danger}>{error}</AppText></AppCard> : null}<AppButton loading={saving} onPress={() => void save()} title="تسجيل المريض في قائمة الانتظار" />
  </Screen>;
}

const styles = StyleSheet.create({ top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md }, heading: { flex: 1, alignItems: 'flex-end' }, form: { gap: spacing.md }, search: { minHeight: 54, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, flexDirection: 'row', alignItems: 'center', paddingHorizontal: spacing.md }, input: { flex: 1, color: colors.text, fontFamily: fonts.regular, textAlign: 'right' }, field: { minHeight: 54, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: spacing.md, color: colors.text, fontFamily: fonts.regular, textAlign: 'right' }, complaint: { minHeight: 92, paddingTop: spacing.md, textAlignVertical: 'top' }, choice: { flexDirection: 'row', alignItems: 'center', padding: spacing.md, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md }, choiceCopy: { flex: 1, alignItems: 'flex-end' }, selected: { borderColor: colors.primary, backgroundColor: colors.accentSoft }, newPatient: { gap: spacing.md, paddingTop: spacing.sm }, row: { flexDirection: 'row', gap: spacing.md }, flex: { flex: 1 }, doctors: { gap: spacing.sm }, doctor: { padding: spacing.md, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, alignItems: 'flex-end' }, source: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm }, error: { backgroundColor: colors.dangerSoft, alignItems: 'flex-end' }, success: { alignItems: 'center', gap: spacing.md }, successIcon: { width: 68, height: 68, borderRadius: 24, backgroundColor: colors.successSoft, alignItems: 'center', justifyContent: 'center' } });
