import Ionicons from '@expo/vector-icons/Ionicons';
import { Camera, CameraView, useCameraPermissions, type BarcodeScanningResult } from 'expo-camera';
import * as ImagePicker from 'expo-image-picker';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Modal, Pressable, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { IconButton } from '@/components/ui/icon-button';
import { Screen } from '@/components/ui/screen';
import { apiClient, type ActivationPreview } from '@/services/api-client';
import { useDemo } from '@/state/demo-context';
import { colors, fonts, radii, spacing } from '@/theme';

function extractToken(value: string) {
  const trimmed = value.trim();
  try { return new URL(trimmed).searchParams.get('token') ?? trimmed; } catch { return trimmed; }
}

export default function ActivatePatientScreen() {
  const params = useLocalSearchParams<{ token?: string }>();
  const { activateWithQr } = useDemo();
  const [permission, requestPermission] = useCameraPermissions();
  const [scannerOpen, setScannerOpen] = useState(false);
  const [token, setToken] = useState('');
  const [preview, setPreview] = useState<ActivationPreview | null>(null);
  const [email, setEmail] = useState(''); const [password, setPassword] = useState(''); const [confirm, setConfirm] = useState('');
  const [loading, setLoading] = useState(false); const [error, setError] = useState('');

  const validate = async (raw: string) => {
    const parsed = extractToken(raw); setLoading(true); setError('');
    try { const result = await apiClient.validateActivation(parsed); setToken(parsed); setPreview(result); setScannerOpen(false); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'QR غير صالح أو انتهت صلاحيته.'); }
    finally { setLoading(false); }
  };

  useEffect(() => {
    if (!params.token) return;
    let active = true;
    const parsed = extractToken(params.token);
    void apiClient.validateActivation(parsed).then((result) => {
      if (!active) return;
      setToken(parsed); setPreview(result); setError('');
    }).catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : 'QR غير صالح أو انتهت صلاحيته.'); });
    return () => { active = false; };
  }, [params.token]);

  const openScanner = async () => {
    if (!permission?.granted) { const result = await requestPermission(); if (!result.granted) return setError('اسمح باستخدام الكاميرا لمسح QR.'); }
    setScannerOpen(true);
  };
  const uploadQr = async () => {
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 1 });
    if (result.canceled) return;
    const found = await Camera.scanFromURLAsync(result.assets[0].uri, ['qr']);
    if (!found.length) return setError('لم يتم العثور على QR واضح في الصورة.');
    await validate(found[0].data);
  };
  const activate = async () => {
    if (!email.trim() || password.length < 8) return setError('أدخل بريدًا صحيحًا وكلمة مرور من 8 أحرف على الأقل.');
    if (password !== confirm) return setError('كلمتا المرور غير متطابقتين.');
    setLoading(true); setError('');
    const result = await activateWithQr({ token, email: email.trim(), password });
    setLoading(false);
    if (!result.ok) return setError(result.message ?? 'تعذر إكمال التسجيل.');
    router.replace({ pathname: '/patient/onboarding/conversation', params: { entry: 'initial' } });
  };

  return (
    <Screen contentStyle={styles.content}>
      <View style={styles.page}>
        <View style={styles.top}><IconButton icon="arrow-back" onPress={() => preview ? setPreview(null) : router.back()} /><View style={styles.heading}><AppText variant="title">{preview ? 'Complete Your Profile' : 'Upload Your QR Code'}</AppText><AppText color={colors.textSecondary}>{preview ? 'أكمل بيانات الدخول فقط' : 'امسح الكود أو اختر صورته من الهاتف'}</AppText></View></View>
        {!preview ? <>
          <View style={styles.qrHero}><Ionicons color={colors.primary} name="qr-code-outline" size={88} /><AppText color={colors.textSecondary} style={styles.center}>استخدم QR الصادر من العيادة. لا يحتوي الكود على بياناتك الطبية.</AppText></View>
          <View style={styles.actions}><AppButton icon="camera-outline" loading={loading} onPress={() => void openScanner()} title="Scan QR using camera" /><AppButton icon="images-outline" onPress={() => void uploadQr()} title="Upload QR image from gallery" variant="outline" /></View>
        </> : <AppCard blur style={styles.form}>
          <View style={styles.patientBox}><Ionicons color={colors.success} name="checkmark-circle" size={28} /><View style={styles.patientCopy}><AppText variant="label">Patient Name</AppText><AppText>{preview.patient_name}</AppText><AppText color={colors.textSecondary} variant="caption">Age: {preview.age ?? 'غير مسجل'}</AppText></View></View>
          <Field onChangeText={setEmail} placeholder="Email" value={email} />
          <Field onChangeText={setPassword} placeholder="Password" secureTextEntry value={password} />
          <Field onChangeText={setConfirm} placeholder="Confirm Password" secureTextEntry value={confirm} />
          <AppButton loading={loading} onPress={() => void activate()} title="Complete Registration" />
        </AppCard>}
        {error ? <View style={styles.error}><Ionicons color={colors.danger} name="alert-circle-outline" size={18} /><AppText color={colors.danger} style={styles.errorText}>{error}</AppText></View> : null}
      </View>
      <Modal animationType="slide" onRequestClose={() => setScannerOpen(false)} visible={scannerOpen}>
        <SafeAreaView style={styles.cameraPage}><View style={styles.cameraTop}><Pressable onPress={() => setScannerOpen(false)} style={styles.close}><Ionicons color={colors.text} name="close" size={25} /></Pressable><AppText color={colors.white} variant="title">وجّه الكاميرا نحو QR</AppText></View><CameraView barcodeScannerSettings={{ barcodeTypes: ['qr'] }} onBarcodeScanned={(event: BarcodeScanningResult) => void validate(event.data)} style={styles.camera}><View style={styles.frame} /></CameraView></SafeAreaView>
      </Modal>
    </Screen>
  );
}

function Field(props: React.ComponentProps<typeof TextInput>) { return <TextInput {...props} autoCapitalize="none" placeholderTextColor={colors.inkMuted} style={styles.input} />; }
const styles = StyleSheet.create({
  content: { flexGrow: 1, alignItems: 'center' }, page: { width: '100%', maxWidth: 560, gap: spacing.xl }, top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md }, heading: { flex: 1, alignItems: 'flex-end' },
  qrHero: { minHeight: 290, backgroundColor: colors.card, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, alignItems: 'center', justifyContent: 'center', gap: spacing.xl, padding: spacing.xxl }, center: { textAlign: 'center' }, actions: { gap: spacing.md }, form: { gap: spacing.md },
  patientBox: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, borderRadius: radii.md, backgroundColor: colors.successSoft }, patientCopy: { flex: 1, alignItems: 'flex-end' },
  input: { minHeight: 56, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: spacing.md, color: colors.text, fontFamily: fonts.regular, textAlign: 'left', writingDirection: 'ltr', backgroundColor: colors.inputSurface },
  error: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm, padding: spacing.md, borderRadius: radii.md, backgroundColor: colors.dangerSoft }, errorText: { flex: 1 },
  cameraPage: { flex: 1, backgroundColor: '#111' }, cameraTop: { minHeight: 70, padding: spacing.md, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }, close: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.card, alignItems: 'center', justifyContent: 'center' }, camera: { flex: 1, alignItems: 'center', justifyContent: 'center' }, frame: { width: 250, height: 250, borderRadius: 24, borderWidth: 3, borderColor: colors.white },
});
