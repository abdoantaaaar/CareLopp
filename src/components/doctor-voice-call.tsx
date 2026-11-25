import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus, useAudioRecorder, useAudioRecorderState } from 'expo-audio';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { authTokenStore } from '@/services/api-client';
import { deleteTemporaryAudio } from '@/services/temporary-audio';
import { DoctorAssistantVoiceSocket, type DoctorAssistantUIAction } from '@/services/doctor-assistant-voice-socket';
import type { DoctorFollowUpProposal } from '@/services/assistant-service';
import { VoiceActivityDetector, DOCTOR_VOICE_ACTIVITY_CONFIG } from '@/services/voice-call-state';
import { VOICE_RECORDING_OPTIONS } from '@/services/voice-recording-options';
import { colors, radii, spacing } from '@/theme';
import { AppText } from './ui/app-text';
import { CareLoopVoiceOrb } from './careloop-voice-orb';
import { CareLoopOrbStage } from './ui/careloop-orb-stage';

interface DoctorVoiceCallProps {
  centered?: boolean;
  patientId?: string | null;
  onAttachments?: (attachments: { id: string; filename: string; mimeType: string; patientId: string; prescriptionId?: string | null; side?: string | null }[]) => void;
  onDocumentActions?: (actions: DoctorAssistantUIAction[], attachments: { id: string; filename: string; mimeType: string; patientId: string; prescriptionId?: string | null; side?: string | null }[]) => void;
  onFollowUpProposal?: (proposal: DoctorFollowUpProposal) => void;
  onPatientResolved?: (patientId: string) => void;
}

export function DoctorVoiceCall({ patientId, onAttachments, onDocumentActions, onFollowUpProposal, onPatientResolved, centered = false }: DoctorVoiceCallProps) {
  const [active, setActive] = useState(false);
  const [recording, setRecording] = useState(false);
  const [needsRetry, setNeedsRetry] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [hasReply, setHasReply] = useState(false);
  const [status, setStatus] = useState('جاهز للمحادثة الصوتية');
  const socketRef = useRef<DoctorAssistantVoiceSocket | null>(null);
  const finishingRef = useRef(false);
  const activeRef = useRef(false);
  const recordingRef = useRef(false);
  const startingRef = useRef(false);
  const recordingStartingRef = useRef(false);
  const playbackHandled = useRef(true);
  const resumeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const recorder = useAudioRecorder(VOICE_RECORDING_OPTIONS);
  const recorderState = useAudioRecorderState(recorder, 120);
  const player = useAudioPlayer(null, { downloadFirst: false, updateInterval: 100 });
  const playerStatus = useAudioPlayerStatus(player);
  const vad = useRef(new VoiceActivityDetector(DOCTOR_VOICE_ACTIVITY_CONFIG));
  const audioCleanup = useRef<(() => Promise<void>) | null>(null);
  const lastAudioUri = useRef<string | null>(null);

  const beginRecording = useCallback(async () => {
    if (!activeRef.current || recordingRef.current || recordingStartingRef.current) return;
    recordingStartingRef.current = true;
    try {
      setNeedsRetry(false);
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
      await recorder.prepareToRecordAsync(VOICE_RECORDING_OPTIONS);
      if (!activeRef.current) return;
      vad.current.reset(); recorder.record({ forDuration: 60 }); recordingRef.current = true; setRecording(true); setStatus('اسمعك... اتكلم براحتك');
    } finally { recordingStartingRef.current = false; }
  }, [recorder]);
  const beginRecordingRef = useRef(beginRecording);
  useEffect(() => { beginRecordingRef.current = beginRecording; }, [beginRecording]);

  const finishRecording = useCallback(async () => {
    if (!recording || finishingRef.current || !socketRef.current) return;
    finishingRef.current = true; recordingRef.current = false; setRecording(false); setStatus('برجع في كلامك...');
    try {
      await recorder.stop();
      const uri = recorder.uri;
      if (!uri) throw new Error('التسجيل فاضي.');
      await socketRef.current.sendRecording(uri, `doctor-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
      await deleteTemporaryAudio(uri);
    } catch (error) {
      setNeedsRetry(true);
      setStatus(error instanceof Error ? error.message : 'تعذر إرسال التسجيل.');
    } finally { finishingRef.current = false; }
  }, [recorder, recording]);

  const endCall = useCallback(() => {
    if (resumeTimer.current) clearTimeout(resumeTimer.current);
    playbackHandled.current = true;
    player.pause();
    void audioCleanup.current?.(); audioCleanup.current = null;
    if (recordingRef.current) void recorder.stop().catch(() => undefined);
    setNeedsRetry(false); setSpeaking(false);
    recordingRef.current = false; activeRef.current = false; socketRef.current?.close(); socketRef.current = null; setRecording(false); setActive(false); setStatus('انتهت المكالمة');
  }, [player, recorder]);

  const startCall = useCallback(async () => {
    if (active || startingRef.current) return;
    startingRef.current = true;
    setStatus('بجهّز الميكروفون واتصال الصوت...');
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) { setStatus('اسمح باستخدام الميكروفون لبدء المكالمة.'); return; }
      const token = await authTokenStore.get();
      if (!token) { setStatus('انتهت جلسة الدخول.'); return; }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
      const socket = new DoctorAssistantVoiceSocket({
        onEvent: (event) => {
          if (socketRef.current !== socket) return;
          if (event.type === 'session_ready') setStatus('الصوت اتصل. المساعد بيجهز...');
          if (event.type === 'assistant_response') { setHasReply(true); lastAudioUri.current = null; }
          if (event.type === 'assistant_response' || event.type === 'assistant_audio_start') setStatus('بنجهّز رد الصوت...');
          if (event.type === 'assistant_response' && event.patient_id) onPatientResolved?.(event.patient_id);
          if (event.type === 'assistant_response' && event.proposed_followup) onFollowUpProposal?.({
            patientId: event.proposed_followup.patient_id,
            patientName: event.proposed_followup.patient_name,
            sourceReportId: event.proposed_followup.source_report_id,
            dueAt: event.proposed_followup.due_at,
            delayMinutes: event.proposed_followup.delay_minutes,
          });
          if (event.type === 'transcribing') setStatus('بحول كلامك لنص...');
          if (event.type === 'processing') setStatus('لحظة، بجهزلك الرد...');
          if (event.type === 'recoverable_error') {
            setNeedsRetry(true); setSpeaking(false);
            const messages: Record<string, string> = {
              voice_unavailable: 'تعذر تشغيل صوت الرد. اضغط حاول تاني لتكمل.',
              voice_credits_exhausted: 'رصيد ElevenLabs خلص. زوّد رصيد خدمة الصوت من حساب المزوّد، وتقدر تكمل بالشات دلوقتي.',
              voice_authentication_failed: 'خدمة الصوت محتاجة مراجعة المفتاح وصلاحية تحويل النص لصوت في إعدادات السيرفر. تقدر تكمل بالشات.',
              voice_not_configured: 'خدمة الصوت مش متفعّلة في إعدادات السيرفر. تقدر تكمل بالشات.',
              voice_selection_unavailable: 'الصوت المختار مش متاح لحساب ElevenLabs. راجع إعداد الصوت في السيرفر.',
              voice_busy: 'خدمة الصوت مشغولة مؤقتًا. استنى لحظة وبعدها اضغط إعادة سماع الرد.',
              voice_timeout: 'خدمة الصوت اتأخرت. تقدر تعيد سماع الرد من غير ما تعيد سؤالك.',
              voice_input_rejected: 'خدمة الصوت رفضت تجهيز الرد. تقدر تكمل بالشات؛ محتاجين مراجعة إعدادات وحدود النص في السيرفر.',
              audio_playback_unavailable: 'تعذر تجهيز صوت الرد. اضغط إعادة سماع الرد أو كمل بسؤال جديد.',
              assistant_busy: 'خدمة المساعد وصلت للحد المؤقت. استنى شوية واضغط حاول تاني.',
              assistant_timeout: 'الرد أخد وقت أطول من المتوقع. اضغط حاول تاني لتكمل.',
              transcription_unavailable: 'تعذر تفريغ التسجيل. اضغط حاول تاني واتكلم بوضوح.',
            };
            setStatus(messages[event.code ?? ''] ?? 'تعذر إكمال الدور. اضغط حاول تاني لتكمل المحادثة.');
          }
          if (event.attachments?.length) {
            const attachments = event.attachments.map((item) => ({ id: item.document_id, filename: item.filename, mimeType: item.mime_type, patientId: item.patient_id, prescriptionId: item.prescription_id, side: item.side }));
            onAttachments?.(attachments);
            if (event.ui_actions?.length) onDocumentActions?.(event.ui_actions, attachments);
          }
        },
        onAudio: async (_turnId, audio) => {
          if (!activeRef.current || socketRef.current !== socket) { await audio.cleanup?.(); return; }
          try {
            await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
            if (!activeRef.current || socketRef.current !== socket) { await audio.cleanup?.(); return; }
            await audioCleanup.current?.(); audioCleanup.current = audio.cleanup;
            lastAudioUri.current = audio.uri;
            playbackHandled.current = false;
            setSpeaking(true); setNeedsRetry(false); setStatus('المساعد بيتكلم...');
            player.replace(audio.uri); player.play();
          } catch (error) {
            await audio.cleanup?.();
            if (audioCleanup.current === audio.cleanup) audioCleanup.current = null;
            throw error;
          }
        },
        onDisconnect: (reason) => { if (socketRef.current !== socket) return; if (recordingRef.current) void recorder.stop().catch(() => undefined); player.pause(); activeRef.current = false; recordingRef.current = false; setSpeaking(false); setStatus(reason); setActive(false); setRecording(false); },
      });
      socketRef.current = socket; activeRef.current = true; setActive(true); await socket.connect(token, patientId); socket.startCall();
    } catch (error) { activeRef.current = false; recordingRef.current = false; socketRef.current?.close(); socketRef.current = null; setStatus(error instanceof Error ? error.message : 'تعذر تشغيل الميكروفون. على الويب افتح localhost أو HTTPS وراجع الإذن.'); setActive(false); }
    finally { startingRef.current = false; }
  }, [active, onAttachments, onDocumentActions, onFollowUpProposal, onPatientResolved, patientId, player, recorder]);

  useEffect(() => {
    if (!activeRef.current || !recordingRef.current || !recorderState.isRecording) return;
    const decision = vad.current.update(recorderState.metering);
    if (decision === 'end_turn') void finishRecording();
    if (decision === 'no_speech') { recordingRef.current = false; void recorder.stop().finally(() => { setRecording(false); setNeedsRetry(true); setStatus('خد وقتك. اضغط حاول تاني لما تكون جاهز.'); }); }
  }, [finishRecording, recorder, recorderState.isRecording, recorderState.metering, recorderState.durationMillis]);

  useEffect(() => {
    // didJustFinish can be a single native status event. A React effect cleanup
    // could cancel the resume timer when the next status cleared that flag.
    const subscription = player.addListener('playbackStatusUpdate', (event) => {
      if (!activeRef.current || playbackHandled.current) return;
      if (event.error) {
        playbackHandled.current = true;
        setNeedsRetry(true); setSpeaking(false); setStatus('تعذر تشغيل صوت المساعد. اضغط إعادة سماع الرد.');
      } else if (event.didJustFinish) {
        playbackHandled.current = true;
        setSpeaking(false);
        resumeTimer.current = setTimeout(() => {
          resumeTimer.current = null;
          void beginRecordingRef.current().catch(() => { setNeedsRetry(true); setStatus('تعذر فتح الميكروفون. حاول تاني.'); });
        }, 250);
      }
    });
    return () => subscription.remove();
  }, [player]);

  useEffect(() => {
    if (!active || !speaking || needsRetry || playerStatus.playing) return;
    const loading = !playerStatus.isLoaded || playerStatus.isBuffering;
    const timer = setTimeout(() => { playbackHandled.current = true; player.pause(); setNeedsRetry(true); setSpeaking(false); setStatus(loading ? 'تحميل الصوت اتأخر. اضغط إعادة سماع الرد من غير ما تعيد سؤالك.' : 'الصوت ما بدأش. اضغط إعادة سماع الرد.'); }, loading ? 15000 : 4000);
    return () => clearTimeout(timer);
  }, [active, speaking, needsRetry, player, playerStatus.playing, playerStatus.isLoaded, playerStatus.isBuffering]);

  const replayReply = async () => {
    setNeedsRetry(false);
    if (recordingRef.current) { recordingRef.current = false; setRecording(false); await recorder.stop(); }
    await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
    setStatus('بنشغّل آخر رد...');
    if (lastAudioUri.current) { playbackHandled.current = false; player.replace(lastAudioUri.current); player.play(); setSpeaking(true); }
    else socketRef.current?.replayReply();
  };

  useEffect(() => {
    if (!socketRef.current?.selectPatient(patientId ?? null)) return;
    if (resumeTimer.current) clearTimeout(resumeTimer.current);
    playbackHandled.current = true;
    lastAudioUri.current = null; setHasReply(false); setSpeaking(false); player.pause();
    if (recordingRef.current) { recordingRef.current = false; setRecording(false); void recorder.stop().catch(() => undefined); }
    setNeedsRetry(true); setStatus('اتغيّر سياق المريض. اضغط حاول تاني لما تكون جاهز.');
  }, [patientId, player, recorder]);
  useEffect(() => () => { activeRef.current = false; if (resumeTimer.current) clearTimeout(resumeTimer.current); socketRef.current?.close(); if (recordingRef.current) void recorder.stop().catch(() => undefined); void audioCleanup.current?.(); }, [recorder]);

  const orbState = !active ? 'idle' : needsRetry ? 'error' : recording ? 'listening' : speaking && playerStatus.playing ? 'speaking' : 'processing';

  return (
    <View style={[styles.callPanel, centered && styles.centered]}>
      <CareLoopOrbStage fill={centered} state={orbState}>
        <CareLoopVoiceOrb isCallActive={active} size={340} state={orbState} />
      </CareLoopOrbStage>
      <View style={styles.copy}>
        <AppText color={colors.textSecondary} style={styles.status} variant="caption">{status}</AppText>
      </View>
      <View style={styles.actions}>
        <Pressable accessibilityLabel={active ? 'إنهاء الصوت' : 'ابدأ الصوت'} accessibilityRole="button" onPress={() => active ? endCall() : void startCall()} style={[styles.button, active && styles.endButton]}>
          {active && recording ? <ActivityIndicator color={colors.white} size="small" /> : null}
          <AppText color={colors.white} variant="label">{active ? 'إنهاء الصوت' : 'ابدأ الصوت'}</AppText>
        </Pressable>
        {active && needsRetry ? <Pressable accessibilityRole="button" onPress={() => void beginRecording().catch(() => setStatus('تعذر فتح الميكروفون. راجع الإذن وحاول تاني.'))} style={styles.secondaryButton}><AppText color={colors.textOnDark} variant="label">حاول تاني</AppText></Pressable> : null}
        {active && needsRetry && hasReply ? <Pressable accessibilityRole="button" onPress={() => void replayReply().catch(() => { setNeedsRetry(true); setStatus('تعذر إعادة الصوت. تقدر تكمل بسؤال جديد.'); })} style={styles.secondaryButton}><AppText color={colors.textOnDark} variant="label">إعادة سماع الرد</AppText></Pressable> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  centered: { flexGrow: 1, flexBasis: 0, paddingBottom: spacing.lg },
  callPanel: { width: '100%', alignItems: 'center', gap: spacing.md },
  copy: { width: '100%', alignItems: 'center', gap: spacing.xs },
  status: { textAlign: 'center' },
  actions: { width: '100%', flexDirection: 'row-reverse', flexWrap: 'wrap', justifyContent: 'center', gap: spacing.sm },
  button: { minHeight: 48, minWidth: 150, paddingHorizontal: spacing.lg, borderRadius: radii.button, flexDirection: 'row-reverse', gap: spacing.sm, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.primary },
  secondaryButton: { minHeight: 48, paddingHorizontal: spacing.lg, borderRadius: radii.button, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.elevatedNavy, borderWidth: 1, borderColor: colors.darkBorder },
  endButton: { backgroundColor: colors.danger },
});
