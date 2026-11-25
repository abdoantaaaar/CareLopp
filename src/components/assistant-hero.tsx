import Ionicons from '@expo/vector-icons/Ionicons';
import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioPlayer, useAudioRecorder, useAudioRecorderState } from 'expo-audio';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import type { AssistantChoice, AssistantConversationTurn, AssistantReply, DoctorFollowUpProposal } from '@/services/assistant-service';
import { deleteTemporaryAudio } from '@/services/temporary-audio';
import { VoiceActivityDetector, DOCTOR_VOICE_ACTIVITY_CONFIG } from '@/services/voice-call-state';
import { VOICE_RECORDING_OPTIONS } from '@/services/voice-recording-options';
import { colors, fonts, radii, spacing } from '@/theme';
import type { UserRole } from '@/types';
import { AppButton } from './ui/app-button';
import { AppText } from './ui/app-text';

type SourceVisit = NonNullable<AssistantReply['sourceVisits']>[number];

interface AssistantMessage {
  id: string;
  sender: 'assistant' | 'user';
  text: string;
  supportingText?: string;
  sourceVisits?: SourceVisit[];
  choices?: AssistantChoice[];
  attachments?: NonNullable<AssistantReply['attachments']>;
  followUpProposal?: DoctorFollowUpProposal;
  followUpError?: string;
  isError?: boolean;
}

interface AssistantHeroProps {
  role: UserRole;
  displayName: string;
  contextLabel?: string;
  onChoiceSelect?: (choice: AssistantChoice) => string | void;
  onClearContext?: () => void;
  onTextSubmit?: (text: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onVoiceSubmit?: (uri: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onSourcePress?: (source: SourceVisit) => void;
  onAttachmentPress?: (attachment: NonNullable<AssistantReply['attachments']>[number]) => void;
  onFollowUpConfirm?: (proposal: DoctorFollowUpProposal) => Promise<string>;
}

export function AssistantHero({ role, displayName, contextLabel, onChoiceSelect, onClearContext, onTextSubmit, onVoiceSubmit, onSourcePress, onAttachmentPress, onFollowUpConfirm }: AssistantHeroProps) {
  const firstName = displayName.trim().split(' ')[0] || 'أهلًا';
  const greeting = role === 'doctor'
    ? 'أهلًا يا دكتور. اسأل عن يومك، أو كلّمني بشكل طبيعي عن مريض مرتبط.'
    : `أهلًا يا ${firstName}. اكتب سؤالك عن زياراتك أو تعليمات المتابعة المعتمدة.`;
  const subtitle = role === 'doctor' ? 'حساب الطبيب' : 'حساب المريض';
  const [messages, setMessages] = useState<AssistantMessage[]>([
    { id: 'greeting', sender: 'assistant', text: greeting },
  ]);
  const [input, setInput] = useState('');
  const [processing, setProcessing] = useState(false);
  const [hasError, setHasError] = useState(false);
  const [confirmingFollowUp, setConfirmingFollowUp] = useState('');
  const [recording, setRecording] = useState(false);
  const recorder = useAudioRecorder(VOICE_RECORDING_OPTIONS);
  const recorderState = useAudioRecorderState(recorder, 120);
  const player = useAudioPlayer(null, { downloadFirst: true });
  const vad = useRef(new VoiceActivityDetector(role === 'doctor' ? DOCTOR_VOICE_ACTIVITY_CONFIG : undefined));
  const finishingVoice = useRef(false);
  const submittingRef = useRef(false);
  const messageSequence = useRef(0);

  const nextMessageId = (sender: AssistantMessage['sender']) => {
    messageSequence.current += 1;
    return `${sender}-${Date.now()}-${messageSequence.current}`;
  };

  const sendText = async () => {
    const text = input.trim();
    if (!text || submittingRef.current) return;
    submittingRef.current = true;
    setProcessing(true);
    setHasError(false);
    setInput('');
    const history = messages
      .filter((message) => message.id !== 'greeting' && !message.isError)
      .slice(-8)
      .map((message) => ({ role: message.sender, content: message.text }));
    setMessages((current) => [...current, { id: nextMessageId('user'), sender: 'user', text }]);

    try {
      const reply = onTextSubmit
        ? await onTextSubmit(text, history)
        : { text: 'المساعد غير متصل بالخادم حاليًا.' };
      setMessages((current) => [
        ...current,
        {
          id: nextMessageId('assistant'),
          sender: 'assistant',
          text: reply.text,
          supportingText: reply.source,
          sourceVisits: reply.sourceVisits,
          choices: reply.choices,
          attachments: reply.attachments,
          followUpProposal: reply.followUpProposal,
        },
      ]);
    } catch (error) {
      setHasError(true);
      setMessages((current) => [
        ...current,
        {
          id: nextMessageId('assistant'),
          sender: 'assistant',
          text: error instanceof Error ? error.message : 'تعذر إنشاء الإجابة الآن. حاول مرة أخرى.',
          isError: true,
        },
      ]);
    } finally {
      submittingRef.current = false;
      setProcessing(false);
    }
  };

  const finishVoice = useCallback(async () => {
    if (!recording || finishingVoice.current || submittingRef.current) return;
    finishingVoice.current = true;
    setRecording(false);
    try {
      await recorder.stop();
      const uri = recorder.uri;
      if (!uri || !onVoiceSubmit) return;
      submittingRef.current = true; setProcessing(true); setHasError(false);
      const history = messages.filter((message) => message.id !== 'greeting' && !message.isError).slice(-8).map((message) => ({ role: message.sender, content: message.text }));
      const reply = await onVoiceSubmit(uri, history);
      setMessages((current) => [...current,
        { id: nextMessageId('user'), sender: 'user', text: reply.transcript || 'سؤال صوتي' },
        { id: nextMessageId('assistant'), sender: 'assistant', text: reply.text, sourceVisits: reply.sourceVisits, attachments: reply.attachments, followUpProposal: reply.followUpProposal },
      ]);
      if (reply.audioUrl) {
        await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
        player.replace(reply.audioUrl); player.play();
      }
      await deleteTemporaryAudio(uri);
    } catch (error) {
      setHasError(true);
      setMessages((current) => [...current, { id: nextMessageId('assistant'), sender: 'assistant', text: error instanceof Error ? error.message : 'تعذر إرسال السؤال الصوتي.', isError: true }]);
    } finally {
      submittingRef.current = false; setProcessing(false); finishingVoice.current = false;
    }
  }, [messages, onVoiceSubmit, player, recorder, recording]);

  const startVoice = useCallback(async () => {
    if (!onVoiceSubmit || processing || recording) return;
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) throw new Error('اسمح باستخدام الميكروفون من إعدادات التطبيق أو المتصفح.');
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, shouldRouteThroughEarpiece: false, interruptionMode: 'doNotMix' });
      await recorder.prepareToRecordAsync(VOICE_RECORDING_OPTIONS);
      vad.current.reset(); recorder.record({ forDuration: 60 }); setRecording(true);
    } catch {
      setHasError(true);
      setMessages((current) => [...current, { id: nextMessageId('assistant'), sender: 'assistant', text: 'تعذر فتح الميكروفون. راجع الإذن، وعلى الويب استخدم localhost أو رابط HTTPS.', isError: true }]);
    }
  }, [onVoiceSubmit, processing, recorder, recording]);

  useEffect(() => {
    if (!recording || !recorderState.isRecording) return;
    const decision = vad.current.update(recorderState.metering);
    if (decision === 'end_turn') void finishVoice();
    if (decision === 'no_speech') { void recorder.stop().finally(() => setRecording(false)); }
  }, [finishVoice, recorder, recorderState.isRecording, recorderState.metering, recorderState.durationMillis, recording]);

  const selectChoice = (messageId: string, choice: AssistantChoice) => {
    const confirmation = onChoiceSelect?.(choice) ?? `تمام، اخترت ${choice.label}. اسألني الآن عن سجله المعتمد.`;
    setHasError(false);
    setMessages((current) => [
      ...current.map((message) => message.id === messageId ? { ...message, choices: undefined } : message),
      { id: nextMessageId('user'), sender: 'user', text: choice.label },
      { id: nextMessageId('assistant'), sender: 'assistant', text: confirmation },
    ]);
  };

  const confirmFollowUp = async (messageId: string, proposal: DoctorFollowUpProposal) => {
    if (!onFollowUpConfirm || confirmingFollowUp) return;
    setConfirmingFollowUp(messageId);
    setHasError(false);
    try {
      const confirmation = await onFollowUpConfirm(proposal);
      setMessages((current) => current.map((message) => message.id === messageId
        ? { ...message, followUpProposal: undefined, followUpError: undefined }
        : message));
      setMessages((current) => [...current, { id: nextMessageId('assistant'), sender: 'assistant', text: confirmation }]);
    } catch (error) {
      const text = error instanceof Error ? error.message : 'تعذر حفظ موعد المتابعة. حاول مرة أخرى.';
      setMessages((current) => current.map((message) => message.id === messageId ? { ...message, followUpError: text } : message));
    } finally {
      setConfirmingFollowUp('');
    }
  };

  return (
    <View style={styles.container}>
      <View style={styles.header}>
        <View style={styles.assistantIcon}>
          <Ionicons color={colors.primary} name="sparkles-outline" size={21} />
        </View>
        <View style={styles.headerCopy}>
          <AppText style={styles.title} variant="heading">CareLoop</AppText>
          <AppText color={colors.textSecondary} style={styles.subtitle} variant="caption">{subtitle}</AppText>
        </View>
        <View style={styles.statusBadge}>
          <View style={[styles.statusDot, hasError && styles.statusDotError]} />
          <AppText color={colors.textSecondary} variant="caption">{hasError ? 'تعذّر آخر طلب' : 'متاح'}</AppText>
        </View>
      </View>

      {role === 'doctor' && contextLabel ? (
        <Pressable accessibilityLabel="إلغاء سياق المريض الحالي" onPress={onClearContext} style={styles.contextBadge}>
          <Ionicons color={colors.primary} name="close-circle-outline" size={17} />
          <AppText color={colors.primary} style={styles.contextText} variant="caption">
            السياق الحالي: {contextLabel}
          </AppText>
        </Pressable>
      ) : null}

      <ScrollView
        accessibilityLiveRegion="polite"
        contentContainerStyle={styles.conversation}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}>
        {messages.map((message) => (
          <View
            key={message.id}
            style={[
              styles.message,
              message.sender === 'user' ? styles.userMessage : styles.assistantMessage,
              message.isError && styles.errorMessage,
            ]}>
            <AppText
              color={message.sender === 'user' ? colors.white : message.isError ? colors.danger : colors.text}
              style={styles.messageText}>
              {message.text}
            </AppText>
            {message.supportingText ? (
              <AppText color={colors.textSecondary} style={styles.supportingText} variant="caption">
                {message.supportingText}
              </AppText>
            ) : null}
            {message.sourceVisits?.length ? (
              <View style={styles.sourceList}>
                {message.sourceVisits.map((source) => (
                  <Pressable
                    accessibilityHint="يفتح السجل الطبي المصرح به"
                    accessibilityRole="button"
                    disabled={!onSourcePress}
                    key={source.id}
                    onPress={() => onSourcePress?.(source)}
                    style={({ pressed }) => [styles.sourceCard, pressed && styles.pressed]}>
                    <Ionicons color={colors.primary} name="document-text-outline" size={16} />
                    <AppText color={colors.primary} style={styles.sourceLabel} variant="caption">
                      المصدر: {source.label}
                    </AppText>
                    {onSourcePress ? <Ionicons color={colors.secondary} name="chevron-back" size={15} /> : null}
                  </Pressable>
                ))}
              </View>
            ) : null}
            {message.attachments?.length ? (
              <View style={styles.sourceList}>
                {message.attachments.map((attachment) => (
                  <Pressable
                    accessibilityRole="button"
                    key={attachment.id}
                    onPress={() => onAttachmentPress?.(attachment)}
                    style={({ pressed }) => [styles.sourceCard, pressed && styles.pressed]}>
                    <Ionicons color={colors.primary} name="document-attach-outline" size={16} />
                    <AppText color={colors.primary} style={styles.sourceLabel} variant="caption">
                      {attachment.filename} · فتح الملف المحمي
                    </AppText>
                    <Ionicons color={colors.secondary} name="download-outline" size={15} />
                  </Pressable>
                ))}
              </View>
            ) : null}
            {message.followUpProposal && onFollowUpConfirm ? (
              <View style={styles.followUpProposal}>
                <AppText color={colors.primary} variant="label">تأكيد متابعة صوتية جديدة</AppText>
                <AppText style={styles.proposalCopy}>لـ {message.followUpProposal.patientName} · بعد {formatFollowUpDelay(message.followUpProposal.delayMinutes)} من وقت التأكيد</AppText>
                {message.followUpError ? <AppText color={colors.danger} style={styles.proposalCopy}>{message.followUpError}</AppText> : null}
                <AppButton compact loading={confirmingFollowUp === message.id} disabled={Boolean(confirmingFollowUp)} onPress={() => void confirmFollowUp(message.id, message.followUpProposal!)} title="تأكيد الجدولة" />
                <Pressable accessibilityRole="button" onPress={() => setMessages((current) => current.map((item) => item.id === message.id ? { ...item, followUpProposal: undefined } : item))} style={({ pressed }) => [styles.cancelProposal, pressed && styles.pressed]}>
                  <AppText color={colors.textSecondary} variant="caption">إلغاء</AppText>
                </Pressable>
              </View>
            ) : null}
            {message.choices?.length ? (
              <View style={styles.choiceList}>
                {message.choices.map((choice) => (
                  <Pressable
                    accessibilityHint="يختار المريض كسياق للمحادثة الحالية"
                    accessibilityRole="button"
                    key={choice.id}
                    onPress={() => selectChoice(message.id, choice)}
                    style={({ pressed }) => [styles.choiceCard, pressed && styles.pressed]}>
                    <View style={styles.choiceIcon}>
                      <Ionicons color={colors.primary} name="person-outline" size={17} />
                    </View>
                    <View style={styles.choiceCopy}>
                      <AppText style={styles.choiceLabel} variant="label">{choice.label}</AppText>
                      {choice.description ? (
                        <AppText color={colors.textSecondary} style={styles.choiceDescription} variant="caption">
                          {choice.description}
                        </AppText>
                      ) : null}
                    </View>
                    <Ionicons color={colors.secondary} name="chevron-back" size={16} />
                  </Pressable>
                ))}
              </View>
            ) : null}
          </View>
        ))}
        {processing ? (
          <View style={[styles.message, styles.assistantMessage, styles.loadingMessage]}>
            <ActivityIndicator color={colors.primary} size="small" />
            <View style={styles.loadingCopy}>
              <AppText variant="label">لحظة، بجهزلك الرد</AppText>
            </View>
          </View>
        ) : null}
      </ScrollView>

      <View style={styles.composer}>
        <TextInput
          accessibilityLabel="سؤال مساعد CareLoop"
          editable={!processing}
          multiline
          onChangeText={setInput}
          placeholder={role === 'doctor' ? 'اكتب سؤالك أو اسم المريض…' : 'اكتب سؤالك هنا…'}
          placeholderTextColor={colors.inkMuted}
          style={styles.input}
          value={input}
        />
        {onVoiceSubmit ? <Pressable accessibilityLabel={recording ? 'إنهاء السؤال الصوتي' : 'اسأل بصوتك'} disabled={processing} onPress={() => recording ? void finishVoice() : void startVoice()} style={({ pressed }) => [styles.voiceButton, recording && styles.voiceButtonActive, pressed && styles.pressed]}><Ionicons color={recording ? colors.white : colors.primary} name={recording ? 'stop' : 'mic'} size={20} /></Pressable> : null}
        <Pressable
          accessibilityLabel="إرسال السؤال"
          disabled={processing || !input.trim()}
          onPress={() => void sendText()}
          style={({ pressed }) => [
            styles.sendButton,
            (processing || !input.trim()) && styles.sendButtonDisabled,
            pressed && styles.pressed,
          ]}>
          {processing
            ? <ActivityIndicator color={colors.white} size="small" />
            : <Ionicons color={colors.white} name="arrow-back" size={20} />}
        </Pressable>
      </View>

      <View style={styles.safetyNotice}>
        <Ionicons color={colors.secondary} name="shield-checkmark-outline" size={15} />
        <AppText color={colors.textSecondary} style={styles.safetyText} variant="caption">
          يعرض معلومات مصرح بها فقط، ولا يقدم تشخيصًا أو يستبدل المراجعة الطبية.
        </AppText>
      </View>
    </View>
  );
}

function formatFollowUpDelay(minutes: number) {
  if (minutes % 1440 === 0) return `بعد ${minutes / 1440} يوم`;
  if (minutes % 60 === 0) return `بعد ${minutes / 60} ساعة`;
  return `بعد ${minutes} دقيقة`;
}

const styles = StyleSheet.create({
  container: { flex: 1, minHeight: 0, gap: spacing.sm },
  header: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm },
  assistantIcon: { width: 42, height: 42, borderRadius: radii.sm, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.accentSoft },
  headerCopy: { flex: 1, minWidth: 0, alignItems: 'flex-end' },
  title: { fontSize: 18, lineHeight: 26, writingDirection: 'ltr' },
  subtitle: { textAlign: 'right' },
  statusBadge: { flexDirection: 'row-reverse', alignItems: 'center', gap: 5, paddingHorizontal: spacing.sm, paddingVertical: 5, borderRadius: radii.sm, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  statusDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.success },
  statusDotError: { backgroundColor: colors.danger },
  contextBadge: { alignSelf: 'flex-end', flexDirection: 'row', alignItems: 'center', gap: spacing.xs, paddingHorizontal: spacing.sm, paddingVertical: 6, borderRadius: radii.sm, backgroundColor: colors.accentSoft, borderWidth: 1, borderColor: colors.border },
  contextText: { textAlign: 'right' },
  conversation: { flexGrow: 1, justifyContent: 'flex-end', gap: spacing.sm, paddingVertical: spacing.sm },
  message: { maxWidth: '90%', borderRadius: radii.md, paddingHorizontal: spacing.md, paddingVertical: 10, gap: spacing.xs },
  assistantMessage: { alignSelf: 'flex-end', backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderTopRightRadius: 6 },
  userMessage: { alignSelf: 'flex-start', backgroundColor: colors.primary, borderTopLeftRadius: 6 },
  errorMessage: { backgroundColor: colors.dangerSoft, borderColor: colors.danger },
  messageText: { textAlign: 'right', lineHeight: 25 },
  supportingText: { textAlign: 'right', marginTop: 2 },
  loadingMessage: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm },
  loadingCopy: { alignItems: 'flex-end', gap: 1 },
  sourceList: { gap: spacing.xs, marginTop: spacing.xs },
  sourceCard: { minHeight: 40, flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.xs, paddingHorizontal: spacing.sm, paddingVertical: 7, borderRadius: radii.sm, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.accentSoft },
  sourceLabel: { flex: 1, textAlign: 'right' },
  choiceList: { gap: spacing.xs, marginTop: spacing.sm },
  choiceCard: { minHeight: 48, flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.sm, paddingVertical: 7, borderRadius: radii.sm, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background },
  choiceIcon: { width: 32, height: 32, borderRadius: radii.sm, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.accentSoft },
  choiceCopy: { flex: 1, alignItems: 'flex-end' },
  choiceLabel: { textAlign: 'right' },
  choiceDescription: { textAlign: 'right' },
  followUpProposal: { gap: spacing.xs, marginTop: spacing.xs, padding: spacing.sm, borderWidth: 1, borderColor: colors.primary, borderRadius: radii.sm, backgroundColor: colors.accentSoft, alignItems: 'flex-end' },
  proposalCopy: { textAlign: 'right', lineHeight: 22 },
  cancelProposal: { paddingVertical: 5, paddingHorizontal: spacing.sm },
  composer: { minHeight: 56, flexDirection: 'row-reverse', alignItems: 'flex-end', gap: spacing.sm, padding: 6, borderRadius: radii.md, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
  input: { flex: 1, minWidth: 0, minHeight: 42, maxHeight: 104, color: colors.text, fontFamily: fonts.regular, fontSize: 14, textAlign: 'right', writingDirection: 'rtl', paddingHorizontal: spacing.sm, paddingVertical: spacing.sm },
  sendButton: { width: 44, height: 44, borderRadius: radii.button, backgroundColor: colors.primary, alignItems: 'center', justifyContent: 'center' },
  voiceButton: { width: 44, height: 44, borderRadius: radii.button, backgroundColor: colors.accentSoft, alignItems: 'center', justifyContent: 'center' },
  voiceButtonActive: { backgroundColor: colors.danger },
  sendButtonDisabled: { backgroundColor: colors.glassSecondary },
  safetyNotice: { flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'center', gap: 6 },
  safetyText: { flexShrink: 1, textAlign: 'right' },
  pressed: { opacity: 0.72 },
});
