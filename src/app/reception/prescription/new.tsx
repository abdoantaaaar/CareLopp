import Ionicons from '@expo/vector-icons/Ionicons';
import { CameraView } from 'expo-camera';
import { Image } from 'expo-image';
import * as ImagePicker from 'expo-image-picker';
import * as MediaLibrary from 'expo-media-library';
import * as Sharing from 'expo-sharing';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Alert, Platform, Pressable, Share, StyleSheet, TextInput, View } from 'react-native';
import QRCode from 'react-native-qrcode-svg';
import { captureRef } from 'react-native-view-shot';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { IconButton } from '@/components/ui/icon-button';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type ActivationQr, type ReceptionPatient } from '@/services/api-client';
import { colors, fonts, radii, spacing } from '@/theme';

type Step = 'front' | 'back' | 'patient' | 'confirm' | 'success';

export default function NewPrescriptionScreen() {
  const params = useLocalSearchParams<{ patientId?: string; visitId?: string; doctorId?: string }>();
  const [step, setStep] = useState<Step>('front'); const [front, setFront] = useState(''); const [back, setBack] = useState('');
  const [patients, setPatients] = useState<ReceptionPatient[]>([]); const [query, setQuery] = useState(''); const [selected, setSelected] = useState<ReceptionPatient | null>(null);
  const [name, setName] = useState(''); const [phone, setPhone] = useState(''); const [age, setAge] = useState('');
  const [doctors, setDoctors] = useState<{ id: string; name: string }[]>([]); const [doctorId, setDoctorId] = useState('');
  const [saving, setSaving] = useState(false); const [error, setError] = useState(''); const [activation, setActivation] = useState<ActivationQr | null>(null);
  const qrRef = useRef<React.ElementRef<typeof View>>(null);

  useEffect(() => { void authTokenStore.get().then((token) => token ? apiClient.receptionDoctors(token) : []).then((items) => { setDoctors(items); if (params.doctorId && items.some((item) => item.id === params.doctorId)) setDoctorId(params.doctorId); else if (items[0]) setDoctorId(items[0].id); }); }, [params.doctorId]);
  useEffect(() => { if (!params.patientId) return; void authTokenStore.get().then((token) => token ? apiClient.receptionPatient(token, params.patientId!) : null).then((patient) => { if (patient) setSelected(patient); }); }, [params.patientId]);
  useEffect(() => { if (step !== 'patient') return; const timer = setTimeout(() => void authTokenStore.get().then((token) => token ? apiClient.receptionPatients(token, query) : []).then(setPatients), 250); return () => clearTimeout(timer); }, [query, step]);

  const capture = async (side: 'front' | 'back') => {
    setError('');
    try {
      if (Platform.OS !== 'web') {
        const scanned = await CameraView.scanDocumentAsync({ quality: 1, requestPdf: false });
        if (scanned?.pages[0]) { if (side === 'front') setFront(scanned.pages[0]); else setBack(scanned.pages[0]); return; }
      }
      const result = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], allowsEditing: true, quality: 1 });
      if (!result.canceled) { if (side === 'front') setFront(result.assets[0].uri); else setBack(result.assets[0].uri); }
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'تعذر فتح ماسح المستندات.'); }
  };
  const gallery = async (side: 'front' | 'back') => {
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: Platform.OS !== 'web', quality: 1 });
    if (!result.canceled) { if (side === 'front') setFront(result.assets[0].uri); else setBack(result.assets[0].uri); }
  };
  const patientNext = () => {
    if (!selected && name.trim().length < 2) return setError('أدخل اسم المريض أو اختر ملفًا موجودًا.');
    setError(''); setStep('confirm');
  };
  const save = async () => {
    if (!front) return; setSaving(true); setError('');
    try {
      const token = await authTokenStore.get(); if (!token) throw new Error('انتهت جلسة الدخول.');
      const result = await apiClient.savePrescription(token, { frontUri: front, backUri: back || undefined, patientId: selected?.id, patientName: selected ? undefined : name.trim(), patientPhone: selected ? undefined : phone.trim() || undefined, patientAge: selected || !age ? undefined : Number(age), doctorId: doctorId || undefined, visitId: params.visitId });
      setActivation(result.activation); setStep('success');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'تعذر حفظ الروشتة.'); }
    finally { setSaving(false); }
  };
  const shareLink = async () => { if (!activation) return; await Share.share({ title: 'تفعيل حساب CareLoop', message: `افتح الرابط لتفعيل حساب CareLoop:\n${activation.activation_url}` }); };
  const captureQr = async () => { if (!qrRef.current) throw new Error('QR غير جاهز.'); return captureRef(qrRef.current, { format: 'png', quality: 1 }); };
  const saveQr = async () => { if (Platform.OS === 'web') return Alert.alert('غير متاح على الويب', 'استخدم لقطة شاشة أو افتح نافذة المشاركة.'); try { const permission = await MediaLibrary.requestPermissionsAsync(); if (!permission.granted) return; const uri = await captureQr(); await MediaLibrary.Asset.create(uri); Alert.alert('تم الحفظ', 'تم حفظ صورة QR في الصور.'); } catch { Alert.alert('تعذر الحفظ', 'حاول مرة أخرى.'); } };
  const shareQrFile = async () => { if (Platform.OS === 'web' || !(await Sharing.isAvailableAsync())) return shareLink(); const uri = await captureQr(); await Sharing.shareAsync(uri, { mimeType: 'image/png', dialogTitle: 'مشاركة كود تفعيل CareLoop' }); };

  return <Screen><View style={styles.top}><IconButton icon="arrow-back" onPress={() => step === 'front' ? router.back() : setStep(step === 'back' ? 'front' : step === 'patient' ? 'back' : step === 'confirm' ? 'patient' : 'success')} /><View style={styles.heading}><AppText variant="title">إضافة روشتة جديدة</AppText>{step !== 'success' ? <AppText color={colors.textSecondary}>الخطوة {step === 'front' ? 1 : step === 'back' ? 2 : step === 'patient' ? 3 : 4} من 4</AppText> : null}</View></View>
    {step === 'front' ? <CaptureStep image={front} onCamera={() => void capture('front')} onGallery={() => void gallery('front')} onNext={() => front ? setStep('back') : setError('صوّر الوجه الأمامي أولًا.')} title="صوّر الوجه الأمامي للروشتة" /> : null}
    {step === 'back' ? <CaptureStep image={back} onCamera={() => void capture('back')} onGallery={() => void gallery('back')} onNext={() => setStep('patient')} onSkip={() => { setBack(''); setStep('patient'); }} title="هل يوجد بيانات على ظهر الروشتة؟" /> : null}
    {step === 'patient' ? <View style={styles.stack}><AppCard style={styles.form}><AppText variant="heading">تأكيد المريض</AppText><View style={styles.search}><TextInput onChangeText={setQuery} placeholder="ابحث بالاسم أو الهاتف…" placeholderTextColor={colors.inkMuted} style={styles.input} value={query} /><Ionicons color={colors.inkMuted} name="search-outline" size={20} /></View>{patients.slice(0, 5).map((patient) => <Pressable key={patient.id} onPress={() => setSelected(patient)} style={[styles.patientRow, selected?.id === patient.id && styles.selected]}><View style={styles.patientCopy}><AppText variant="label">{patient.full_name}</AppText><AppText color={colors.textSecondary} variant="caption">{patient.phone || 'بدون هاتف'} · ملف {patient.file_id}</AppText></View><Ionicons color={selected?.id === patient.id ? colors.primary : colors.inkMuted} name={selected?.id === patient.id ? 'checkmark-circle' : 'ellipse-outline'} size={23} /></Pressable>)}</AppCard><AppCard style={styles.form}><AppText variant="label">أو أنشئ ملفًا جديدًا</AppText><TextInput onChangeText={(value) => { setName(value); if (value) setSelected(null); }} placeholder="اسم المريض — مطلوب" placeholderTextColor={colors.inkMuted} style={styles.textField} value={name} /><View style={styles.row}><TextInput keyboardType="number-pad" onChangeText={setAge} placeholder="العمر" placeholderTextColor={colors.inkMuted} style={[styles.textField, styles.flex]} value={age} /><TextInput keyboardType="phone-pad" onChangeText={setPhone} placeholder="الهاتف — اختياري" placeholderTextColor={colors.inkMuted} style={[styles.textField, styles.flex]} value={phone} /></View>{doctors.length > 1 ? <View style={styles.doctors}>{doctors.map((doctor) => <Pressable key={doctor.id} onPress={() => setDoctorId(doctor.id)} style={[styles.doctor, doctorId === doctor.id && styles.selected]}><AppText variant="caption">{doctor.name}</AppText></Pressable>)}</View> : null}</AppCard><AppButton onPress={patientNext} title="متابعة" /></View> : null}
    {step === 'confirm' ? <View style={styles.stack}><AppCard style={styles.form}><AppText variant="heading">تأكيد وحفظ</AppText><AppText variant="label">{selected?.full_name ?? name}</AppText><View style={styles.previewRow}><Image contentFit="cover" source={{ uri: front }} style={styles.previewSmall} />{back ? <Image contentFit="cover" source={{ uri: back }} style={styles.previewSmall} /> : null}</View><View style={styles.safeNote}><Ionicons color={colors.success} name="shield-checkmark-outline" size={20} /><AppText color={colors.textSecondary} style={styles.flex} variant="caption">سيتم حفظ الصور الأصلية بأمان بدون OCR أو تحليل AI.</AppText></View></AppCard><AppButton loading={saving} onPress={() => void save()} title="تأكيد وحفظ الروشتة" /></View> : null}
    {step === 'success' ? <View style={styles.success}><View style={styles.successIcon}><Ionicons color={colors.success} name="checkmark-circle" size={62} /></View><AppText variant="title">تم حفظ الروشتة بنجاح</AppText>{activation ? <><AppText color={colors.textSecondary}>كود تفعيل حساب المريض</AppText><View ref={qrRef} collapsable={false} style={styles.qr}><QRCode backgroundColor="#FFFFFF" color="#24313A" size={220} value={activation.activation_url} /></View><AppText color={colors.warning} style={styles.warning} variant="caption">QR صالح لفترة محدودة ويُستخدم مرة واحدة. مشاركة الكود تفتح نافذة المشاركة ولا تعني أنه تم الإرسال.</AppText><AppButton icon="logo-whatsapp" onPress={() => void shareLink()} title="مشاركة عبر WhatsApp" /><AppButton icon="share-outline" onPress={() => void shareQrFile()} title="مشاركة" variant="outline" /><AppButton icon="download-outline" onPress={() => void saveQr()} title="حفظ QR" variant="outline" /></> : <AppText color={colors.success}>حساب المريض مفعّل بالفعل، لذلك لم يتم إصدار QR جديد.</AppText>}<AppButton onPress={() => router.replace('/reception')} title="إنهاء" variant={activation ? 'ghost' : 'primary'} /></View> : null}
    {error ? <View style={styles.error}><AppText color={colors.danger}>{error}</AppText></View> : null}
  </Screen>;
}

function CaptureStep({ title, image, onCamera, onGallery, onNext, onSkip }: { title: string; image: string; onCamera: () => void; onGallery: () => void; onNext: () => void; onSkip?: () => void }) { return <View style={styles.stack}><View style={styles.capture}><AppText style={styles.captureTitle} variant="title">{title}</AppText>{image ? <Image contentFit="contain" source={{ uri: image }} style={styles.preview} /> : <View style={styles.placeholder}><Ionicons color={colors.primary} name="scan-outline" size={65} /><AppText color={colors.textSecondary}>حافظ على وضوح الروشتة وإضاءتها</AppText></View>}<View style={styles.row}><AppButton icon="camera-outline" onPress={onCamera} style={styles.flex} title={image ? 'إعادة التصوير' : 'فتح الكاميرا'} /><AppButton icon="images-outline" onPress={onGallery} style={styles.flex} title="من الصور" variant="outline" /></View></View><AppButton onPress={onNext} title={image || onSkip ? 'متابعة' : 'تأكيد الصورة'} />{onSkip ? <AppButton onPress={onSkip} title="تخطي" variant="ghost" /> : null}</View>; }

const styles = StyleSheet.create({ top: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md }, heading: { flex: 1, alignItems: 'flex-end' }, stack: { gap: spacing.lg }, capture: { minHeight: 420, backgroundColor: colors.card, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, padding: spacing.xl, gap: spacing.lg }, captureTitle: { textAlign: 'right' }, placeholder: { flex: 1, minHeight: 260, borderWidth: 1, borderStyle: 'dashed', borderColor: colors.primary, borderRadius: radii.lg, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center', gap: spacing.md }, preview: { width: '100%', height: 300, borderRadius: radii.md }, previewRow: { flexDirection: 'row-reverse', gap: spacing.md }, previewSmall: { flex: 1, height: 240, borderRadius: radii.md }, row: { flexDirection: 'row', gap: spacing.md }, flex: { flex: 1 }, form: { gap: spacing.md }, search: { minHeight: 54, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, flexDirection: 'row', alignItems: 'center', paddingHorizontal: spacing.md }, input: { flex: 1, color: colors.text, fontFamily: fonts.regular, textAlign: 'right' }, patientRow: { minHeight: 58, flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md }, patientCopy: { flex: 1, alignItems: 'flex-end' }, selected: { borderColor: colors.primary, backgroundColor: colors.accentSoft }, textField: { minHeight: 54, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: spacing.md, color: colors.text, fontFamily: fonts.regular, textAlign: 'right' }, doctors: { flexDirection: 'row-reverse', flexWrap: 'wrap', gap: spacing.sm }, doctor: { padding: spacing.md, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md }, safeNote: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm }, success: { alignItems: 'center', gap: spacing.lg }, successIcon: { width: 96, height: 96, borderRadius: 34, backgroundColor: colors.successSoft, alignItems: 'center', justifyContent: 'center' }, qr: { padding: spacing.xl, backgroundColor: colors.white, borderRadius: radii.lg }, warning: { textAlign: 'center', maxWidth: 420 }, error: { padding: spacing.md, borderRadius: radii.md, backgroundColor: colors.dangerSoft, alignItems: 'flex-end' } });
