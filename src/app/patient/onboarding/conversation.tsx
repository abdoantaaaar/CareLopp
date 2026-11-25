import Ionicons from '@expo/vector-icons/Ionicons';
import {
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioPlayer,
  useAudioPlayerStatus,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import { router, type Href, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { CareLoopVoiceOrb } from '@/components/careloop-voice-orb';
import { CareLoopOrbStage } from '@/components/ui/careloop-orb-stage';
import { Screen } from '@/components/ui/screen';
import {
  apiClient,
  authTokenStore,
  onboardingSpeechUrl,
  type OnboardingSession,
} from '@/services/api-client';
import { dismissOnboardingPrompt } from '@/services/onboarding-prompt-session';
import { fetchProtectedAudio, ProtectedAudioError } from '@/services/protected-audio';
import { deleteTemporaryAudio } from '@/services/temporary-audio';
import { VOICE_RECORDING_OPTIONS } from '@/services/voice-recording-options';
import { OnboardingVoiceSocket } from '@/services/onboarding-voice-socket';
import {
  nextVoiceCallState,
  VoiceActivityDetector,
  type VoiceCallEvent,
  type VoiceCallState,
  type VoiceTurnLatency,
} from '@/services/voice-call-state';
import { useDemo } from '@/state/demo-context';
import { colors, fonts, radii, spacing } from '@/theme';

const CALL_RECORDING_OPTIONS = { ...VOICE_RECORDING_OPTIONS, isMeteringEnabled: true };

const stateLabels: Record<VoiceCallState, string> = {
  idle: 'جاهز لبدء الصوت',
  connecting: 'بنوصل الجلسة الصوتية',
  assistant_speaking: 'CareLoop بيتكلم',
  listening: 'سامعك — اتكلم براحتك',
  patient_speaking: 'بسمع كلامك',
  processing_audio: 'بنفرّغ صوتك',
  assistant_thinking: 'بننظّم المعلومات',
  generating_speech: 'بنجهّز الرد الصوتي',
  paused: 'الجلسة الصوتية متوقفة مؤقتًا',
  error: 'الاتصال الصوتي محتاج محاولة تانية',
  ended: 'الجلسة الصوتية انتهت',
};

function requestId() {
  return `turn-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function PatientVoiceOnboardingScreen() {
  const { sessionId, entry } = useLocalSearchParams<{ sessionId?: string; entry?: string }>();
  const { state } = useDemo();
  const accountId = state.currentUser?.id ?? '';
  const recorder = useAudioRecorder(CALL_RECORDING_OPTIONS);
  const recorderState = useAudioRecorderState(recorder, 100);
  const player = useAudioPlayer(null, { updateInterval: 100, downloadFirst: true });
  const playerStatus = useAudioPlayerStatus(player);

  const mounted = useRef(true);
  const callActiveRef = useRef(false);
  const mutedRef = useRef(false);
  const readyForReviewRef = useRef(false);
  const sessionRef = useRef<OnboardingSession | null>(null);
  const openReview = useCallback(() => {
    const current = sessionRef.current;
    if (current) router.push({ pathname: '/patient/onboarding/review', params: { sessionId: current.session_id } } as Href);
  }, []);
  const messageInFlight = useRef(false);
  const audioInFlight = useRef(false);
  const silenceRestartInFlight = useRef(false);
  const playbackHandled = useRef(false);
  const temporaryRecordingUri = useRef<string | null>(null);
  const voiceCleanup = useRef<(() => Promise<void>) | null>(null);
  const vad = useRef(new VoiceActivityDetector());
  const speechEndedAt = useRef<number | null>(null);
  const playbackRequestedAt = useRef<number | null>(null);
  const ttsPlaybackMarked = useRef(false);
  const pendingLatency = useRef<VoiceTurnLatency | null>(null);
  const pendingFailedTurn = useRef<{ message: string; clientRequestId: string } | null>(null);
  const pendingVoice = useRef<{ session: OnboardingSession; clientRequestId?: string } | null>(null);
  const voiceSocket = useRef<OnboardingVoiceSocket | null>(null);
  const startListeningRef = useRef<() => Promise<void>>(async () => undefined);
  const finishPlaybackRef = useRef<() => Promise<void>>(async () => undefined);

  const [session, setSession] = useState<OnboardingSession | null>(null);
  const [callState, setCallState] = useState<VoiceCallState>('idle');
  const [callActive, setCallActive] = useState(false);
  const [muted, setMuted] = useState(false);
  const [readyForReview, setReadyForReview] = useState(false);
  const [textInput, setTextInput] = useState('');
  const [error, setError] = useState('');
  const [voiceError, setVoiceError] = useState('');
  const [safetyWarning, setSafetyWarning] = useState('');
  const [, setLatency] = useState<VoiceTurnLatency | null>(null);
  const [messageBusy, setMessageBusy] = useState(false);
  const [hasFailedTurn, setHasFailedTurn] = useState(false);

  const transition = useCallback((event: VoiceCallEvent) => {
    setCallState((current) => nextVoiceCallState(current, event));
  }, []);

  const clearVoice = useCallback(async () => {
    player.pause();
    player.replace(null);
    await voiceCleanup.current?.();
    voiceCleanup.current = null;
  }, [player]);

  const stopAndDiscardRecording = useCallback(async () => {
    if (recorder.getStatus().isRecording) {
      try { await recorder.stop(); } catch { /* already stopped */ }
    }
    const uri = recorder.uri;
    if (uri) await deleteTemporaryAudio(uri);
    if (temporaryRecordingUri.current === uri) temporaryRecordingUri.current = null;
  }, [recorder]);

  const startListening = useCallback(async () => {
    if (
      !mounted.current
      || !callActiveRef.current
      || mutedRef.current
      || readyForReviewRef.current
      || audioInFlight.current
      || messageInFlight.current
    ) return;
    try {
      await clearVoice();
      await setAudioModeAsync({
        allowsRecording: true,
        playsInSilentMode: true,
        shouldRouteThroughEarpiece: false,
        interruptionMode: 'doNotMix',
      });
      await recorder.prepareToRecordAsync(CALL_RECORDING_OPTIONS);
      vad.current.reset();
      recorder.record({ forDuration: 60 });
      transition('LISTEN');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تعذر تشغيل الميكروفون. تقدر تكمل بالكتابة.');
      transition('FAIL');
    }
  }, [clearVoice, recorder, transition]);

  useEffect(() => {
    startListeningRef.current = startListening;
  }, [startListening]);

  const playAssistant = useCallback(async (activeSession: OnboardingSession, clientRequestId?: string) => {
    pendingVoice.current = { session: activeSession, clientRequestId };
    const token = await authTokenStore.get();
    if (!token) throw new Error('انتهت جلسة الدخول.');
    await stopAndDiscardRecording();
    await setAudioModeAsync({
      allowsRecording: false,
      playsInSilentMode: true,
      shouldRouteThroughEarpiece: false,
      interruptionMode: 'doNotMix',
    });
    await clearVoice();
    setVoiceError('');
    transition('GENERATE_SPEECH');
    const synthesisStarted = Date.now();
    ttsPlaybackMarked.current = false;
    const audio = await fetchProtectedAudio(onboardingSpeechUrl(activeSession.session_id, clientRequestId), token);
    if (pendingLatency.current) pendingLatency.current.speechSynthesisMs = Date.now() - synthesisStarted;
    voiceCleanup.current = audio.cleanup;
    playbackHandled.current = false;
    player.replace({ uri: audio.uri, name: 'CareLoop' });
    playbackRequestedAt.current = Date.now();
    player.play();
    transition('ASSISTANT_SPEAK');
  }, [clearVoice, player, stopAndDiscardRecording, transition]);

  const processMessage = useCallback(async (message: string, existingRequestId?: string) => {
    const activeSession = sessionRef.current;
    const value = message.trim();
    if (!activeSession || !value || readyForReviewRef.current || messageInFlight.current) return;
    messageInFlight.current = true;
    setMessageBusy(true);
    const clientRequestId = existingRequestId ?? requestId();
    setError('');
    transition('THINK');
    const conversationStarted = Date.now();
    try {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const send = () => apiClient.sendOnboardingMessage(token, {
        sessionId: activeSession.session_id, message: value, clientRequestId,
      });
      let response;
      try {
        response = await send();
      } catch (firstError) {
        const status = (firstError as { status?: number }).status;
        const retryable = firstError instanceof TypeError || [429, 502, 503, 504].includes(status ?? 0);
        if (!retryable || !callActiveRef.current) throw firstError;
        await new Promise((resolve) => setTimeout(resolve, 1_200));
        response = await send();
      }
      if (pendingLatency.current) pendingLatency.current.conversationMs = Date.now() - conversationStarted;
      const patientTurn = {
        id: `${clientRequestId}-local`,
        client_request_id: clientRequestId,
        patient_message: value,
        assistant_message: response.assistant_message,
        selected_topic: response.selected_topic,
        created_at: new Date().toISOString(),
      };
      setTextInput('');
      pendingFailedTurn.current = null;
      setHasFailedTurn(false);
      readyForReviewRef.current = response.ready_for_review;
      setReadyForReview(response.ready_for_review);
      if (response.safety_flags.length) {
        setSafetyWarning('المحادثة العادية اتوقفت لأن كلامك محتاج مساعدة عاجلة من مقدم رعاية.');
      }
      const updatedSession = {
        ...activeSession,
        status: response.status,
        stage: response.stage,
        turns: [...activeSession.turns, patientTurn],
      };
      sessionRef.current = updatedSession;
      setSession(updatedSession);
      messageInFlight.current = false;
      setMessageBusy(false);
      if (!callActiveRef.current) {
        transition(response.ready_for_review ? 'END' : 'RESET');
        return;
      }
      try {
        await playAssistant(updatedSession, clientRequestId);
      } catch (reason) {
        if (reason instanceof ProtectedAudioError && reason.status === 401) await authTokenStore.clear();
        setVoiceError('تعذر تشغيل صوت CareLoop مؤقتًا. تقدر تعيد محاولة الصوت من غير ما تعيد كلامك.');
        if (response.ready_for_review) {
          transition('END');
          openReview();
        } else {
          setError('الصوت مقدرش يشتغل للدور الحالي. حاول تشغيله تاني.');
          transition('FAIL');
        }
      }
    } catch {
      pendingFailedTurn.current = { message: value, clientRequestId };
      setHasFailedTurn(true);
      setError('الخدمة اتأخرت ومقدرتش تكمل الدور. تقدر تحاول نفس الدور تاني من غير ما تعيد كلامك.');
      transition('FAIL');
    } finally {
      messageInFlight.current = false;
      setMessageBusy(false);
    }
  }, [openReview, playAssistant, transition]);

  const finalizePatientTurn = useCallback(async () => {
    if (audioInFlight.current || !sessionRef.current) return;
    audioInFlight.current = true;
    transition('PROCESS_AUDIO');
    let uri: string | null = null;
    try {
      await recorder.stop();
      uri = recorder.uri;
      temporaryRecordingUri.current = uri;
      await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true });
      if (!uri) throw new Error('التسجيل غير متاح. تقدر تكمل بالكتابة.');
      const transcriptionStarted = Date.now();
      pendingLatency.current = {
        endOfSpeechMs: speechEndedAt.current ? Math.max(0, transcriptionStarted - speechEndedAt.current) : 0,
        transcriptionMs: 0,
        conversationMs: 0,
        speechSynthesisMs: 0,
        playbackStartupMs: null,
      };
      const socket = voiceSocket.current;
      if (!socket) throw new Error('اتصال المكالمة مش متاح دلوقتي.');
      await socket.sendRecording(uri, requestId());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تعذر تفريغ التسجيل. تقدر تكمل بالكتابة.');
      transition('FAIL');
    } finally {
      await deleteTemporaryAudio(uri);
      if (temporaryRecordingUri.current === uri) temporaryRecordingUri.current = null;
      audioInFlight.current = false;
    }
  }, [recorder, transition]);

  const restartAfterSilence = useCallback(async () => {
    if (silenceRestartInFlight.current) return;
    silenceRestartInFlight.current = true;
    try {
      await stopAndDiscardRecording();
      if (callActiveRef.current && !mutedRef.current) await startListeningRef.current();
    } finally {
      silenceRestartInFlight.current = false;
    }
  }, [stopAndDiscardRecording]);

  useEffect(() => {
    if (!recorderState.isRecording || !callActiveRef.current || mutedRef.current) return;
    const decision = vad.current.update(recorderState.metering);
    if (decision === 'speech_started') transition('PATIENT_SPEAK');
    if (decision === 'end_turn') {
      speechEndedAt.current = Date.now();
      void finalizePatientTurn();
    }
    if (decision === 'no_speech') void restartAfterSilence();
  }, [finalizePatientTurn, recorderState.isRecording, recorderState.metering, recorderState.durationMillis, restartAfterSilence, transition]);

  const finishPlayback = useCallback(async () => {
    if (playbackHandled.current) return;
    playbackHandled.current = true;
    await clearVoice();
    if (pendingLatency.current) {
      setLatency({ ...pendingLatency.current });
      pendingLatency.current = null;
    }
    pendingVoice.current = null;
    if (!callActiveRef.current) return;
    if (readyForReviewRef.current) {
      callActiveRef.current = false;
      setCallActive(false);
      transition('END');
      openReview();
      return;
    }
    if (mutedRef.current) transition('PAUSE');
    else await startListeningRef.current();
  }, [clearVoice, openReview, transition]);

  useEffect(() => {
    finishPlaybackRef.current = finishPlayback;
  }, [finishPlayback]);

  useEffect(() => {
    const subscription = player.addListener('playbackStatusUpdate', (status) => {
      if (status.playing && !ttsPlaybackMarked.current && playbackRequestedAt.current !== null) {
        ttsPlaybackMarked.current = true;
        if (pendingLatency.current) pendingLatency.current.playbackStartupMs = Date.now() - playbackRequestedAt.current;
      }
      if (status.didJustFinish) void finishPlaybackRef.current();
      if (status.error && !playbackHandled.current) {
        playbackHandled.current = true;
        setVoiceError('تعذر تشغيل صوت CareLoop. تقدر تعيد محاولة الصوت.');
        void clearVoice().then(async () => {
          if (readyForReviewRef.current) openReview();
          else if (callActiveRef.current) {
            setError('الصوت مقدرش يشتغل للدور الحالي. حاول تشغيله تاني.');
            transition('FAIL');
          }
        });
      }
    });
    return () => subscription.remove();
  }, [clearVoice, openReview, player, transition]);

  useEffect(() => {
    mounted.current = true;
    void (async () => {
      try {
        const token = await authTokenStore.get();
        if (!token) throw new Error('انتهت جلسة الدخول.');
        const started = sessionId
          ? await apiClient.onboardingSession(token, sessionId)
          : await apiClient.startOnboarding(token);
        if (!mounted.current) return;
        sessionRef.current = started;
        readyForReviewRef.current = started.status === 'ready_for_review';
        setSession(started);
        setReadyForReview(started.status === 'ready_for_review');
      } catch (reason) {
        if (mounted.current) setError(reason instanceof Error ? reason.message : 'تعذر تحميل المحادثة.');
      }
    })();
    return () => {
      mounted.current = false;
      callActiveRef.current = false;
      voiceSocket.current?.close();
      voiceSocket.current = null;
      void stopAndDiscardRecording();
      void clearVoice();
    };
  }, [clearVoice, sessionId, stopAndDiscardRecording]);

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (nextState) => {
      if (nextState !== 'active' && callActiveRef.current) {
        mutedRef.current = true;
        setMuted(true);
        transition('PAUSE');
        voiceSocket.current?.close();
        voiceSocket.current = null;
        void stopAndDiscardRecording();
        void clearVoice();
      }
    });
    return () => subscription.remove();
  }, [clearVoice, stopAndDiscardRecording, transition]);

  const startCall = async () => {
    const activeSession = sessionRef.current;
    if (!activeSession || readyForReviewRef.current) return;
    setError('');
    setVoiceError('');
    transition('CONNECT');
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) throw new Error('إذن الميكروفون مرفوض. تقدر تستخدم الكتابة بدل المكالمة.');
      callActiveRef.current = true;
      mutedRef.current = false;
      setCallActive(true);
      setMuted(false);
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      voiceSocket.current?.close();
      const socket = new OnboardingVoiceSocket({
        onEvent: (event) => {
          if (!callActiveRef.current) return;
          if (event.type === 'transcribing') transition('PROCESS_AUDIO');
          if (event.type === 'processing') transition('THINK');
          if (event.type === 'assistant_audio_start') transition('GENERATE_SPEECH');
          if (event.type === 'transcription_complete' && pendingLatency.current) {
            pendingLatency.current.transcriptionMs = event.transcription_ms ?? 0;
          }
          if (event.type === 'assistant_response') {
            if (pendingLatency.current) pendingLatency.current.conversationMs = event.conversation_ms ?? 0;
            const isReady = Boolean(event.ready_for_review);
            readyForReviewRef.current = isReady;
            setReadyForReview(isReady);
            const current = sessionRef.current;
            if (current) {
              const updated = {
                ...current,
                status: (event.status as OnboardingSession['status']) ?? current.status,
                stage: (event.stage as OnboardingSession['stage']) ?? current.stage,
              };
              sessionRef.current = updated;
              setSession(updated);
            }
          }
          if (event.type === 'ready_for_review') {
            readyForReviewRef.current = true;
            setReadyForReview(true);
          }
          if (event.type === 'recoverable_error') {
            const voiceOnly = event.code?.startsWith('voice_');
            if (voiceOnly && readyForReviewRef.current) {
              void endCall().then(openReview);
              return;
            }
            if (__DEV__) console.warn('[CareLoop voice] recoverable error:', event.code ?? 'unknown');
            const messageByCode: Record<string, string> = {
              invalid_audio: 'صيغة التسجيل من المتصفح ما كانتش مطابقة. اتصلحت، وابدأ المكالمة من جديد بعد تحديث الصفحة.',
              no_speech_recognized: 'مقدرتش أسمع كلام واضح في التسجيل. اتكلم أقرب للميكروفون وحاول تاني.',
              transcription_timeout: 'تحويل الصوت اتأخر مؤقتًا. حاول نفس الدور تاني.',
              transcription_busy: 'خدمة تحويل الصوت مشغولة مؤقتًا. استنى لحظة وحاول تاني.',
              transcription_unavailable: 'خدمة تحويل الصوت غير متاحة دلوقتي. تقدر تكمل بالكتابة.',
              invalid_structured_output: 'مقدرتش أنظم الرد بشكل آمن. قول نفس المعلومة بجملة أبسط.',
              provider_rate_limit: 'خدمة تنظيم الرد مشغولة مؤقتًا. استنى لحظة وحاول تاني.',
              provider_timeout: 'تنظيم الرد اتأخر مؤقتًا. حاول نفس الدور تاني.',
              duplicate_turn: 'الدور ده اتسجل قبل كده، ومش هنبعته للمزود مرة تانية.',
              incomplete_turn: 'التسجيل ما وصلش كامل. حاول نفس الدور تاني.',
              audio_too_large: 'التسجيل طويل جدًا. اختصر الإجابة وحاول تاني.',
            };
            if (voiceOnly) setVoiceError('تعذر تشغيل صوت CareLoop مؤقتًا. تقدر تكمل بالكتابة.');
            else setError(messageByCode[event.code ?? ''] ?? 'المكالمة اتأخرت في الدور الحالي. حاول تاني من غير ما تعيد إنشاء الجلسة.');
            transition('FAIL');
          }
        },
        onAudio: async (_turnId, audio, event) => {
          if (!callActiveRef.current) {
            await audio.cleanup();
            return;
          }
          await stopAndDiscardRecording();
          await setAudioModeAsync({
            allowsRecording: false,
            playsInSilentMode: true,
            shouldRouteThroughEarpiece: false,
            interruptionMode: 'doNotMix',
          });
          await clearVoice();
          voiceCleanup.current = audio.cleanup;
          playbackHandled.current = false;
          ttsPlaybackMarked.current = false;
          if (pendingLatency.current) pendingLatency.current.speechSynthesisMs = event.tts_total_ms ?? 0;
          player.replace({ uri: audio.uri, name: 'CareLoop' });
          playbackRequestedAt.current = Date.now();
          player.play();
          transition('ASSISTANT_SPEAK');
        },
        onDisconnect: (reason) => {
          if (!callActiveRef.current) return;
          voiceSocket.current = null;
          setError(reason || 'انقطع اتصال المكالمة. حاول تاني.');
          transition('FAIL');
        },
      });
      voiceSocket.current = socket;
      await socket.connect(token, activeSession.session_id);
      socket.startCall();
    } catch (reason) {
      voiceSocket.current?.close();
      voiceSocket.current = null;
      callActiveRef.current = false;
      setCallActive(false);
      setError(reason instanceof Error ? reason.message : 'تعذر بدء المكالمة.');
      transition('FAIL');
    }
  };

  const endCall = async () => {
    callActiveRef.current = false;
    setCallActive(false);
    mutedRef.current = false;
    setMuted(false);
    voiceSocket.current?.close();
    voiceSocket.current = null;
    await stopAndDiscardRecording();
    await clearVoice();
    transition('END');
  };

  const toggleMute = async () => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMuted(next);
    if (next) {
      await stopAndDiscardRecording();
      transition('PAUSE');
    } else if (callActiveRef.current) {
      await startListeningRef.current();
    }
  };

  const continueLater = async () => {
    await endCall();
    dismissOnboardingPrompt(accountId);
    router.replace('/patient');
  };

  const submitText = async () => {
    const value = textInput.trim();
    if (!value) return;
    await processMessage(value);
  };

  const recoverCall = async () => {
    setError('');
    setVoiceError('');
    try {
      const failedTurn = pendingFailedTurn.current;
      if (failedTurn) {
        pendingFailedTurn.current = null;
        setHasFailedTurn(false);
        await processMessage(failedTurn.message, failedTurn.clientRequestId);
        return;
      }
      const failedVoice = pendingVoice.current;
      if (failedVoice) {
        await playAssistant(failedVoice.session, failedVoice.clientRequestId);
        return;
      }
      if (!voiceSocket.current) {
        await startCall();
        return;
      }
      await startListeningRef.current();
    } catch {
      setError('لسه في مشكلة مؤقتة في الاتصال. استنى لحظة وحاول تاني.');
      transition('FAIL');
    }
  };

  const busy = ['connecting', 'processing_audio', 'assistant_thinking', 'generating_speech'].includes(callState);
  const listening = callState === 'listening' || callState === 'patient_speaking';
  const speaking = callState === 'assistant_speaking' && playerStatus.playing;
  const orbState = busy || (callState === 'assistant_speaking' && !speaking) ? 'processing' : speaking ? 'speaking' : listening ? 'listening' : callState === 'error' ? 'error' : 'idle';
  const incomingInitialCall = entry === 'initial' && callState === 'idle' && !readyForReview;

  return (
    <Screen backgroundColor={colors.white} contentStyle={styles.screen}>
      <View style={styles.topRow}>
        <AppButton compact onPress={() => void continueLater()} title="أكمّل بعدين" variant="ghost" />
        <View style={styles.identity}>
          <AppText variant="heading">جلسة صوتية مع CareLoop</AppText>
        </View>
      </View>

      <View style={styles.callScene}>
        <CareLoopOrbStage fill state={orbState}>
          <CareLoopVoiceOrb isCallActive={callActive && callState !== 'paused' && callState !== 'ended'} size={340} state={orbState} />
        </CareLoopOrbStage>
        <AppText style={styles.center} variant="heading">{incomingInitialCall ? 'عندك مكالمة أولى مع CareLoop' : stateLabels[callState]}</AppText>
        {listening ? <AppText color={colors.textSecondary} style={styles.center}>خد راحتك في الكلام؛ هستنى حوالي 3 ثواني بعد ما تسكت.</AppText> : null}
        {!callActive && !readyForReview ? <AppButton disabled={!session} icon="mic" onPress={() => void startCall()} title={incomingInitialCall ? 'ابدأ المكالمة' : callState === 'ended' || callState === 'error' ? 'إعادة تشغيل الصوت' : 'ابدأ الصوت'} /> : null}
        {callActive ? (
          <View style={styles.callActions}>
            <CallControl icon={muted ? 'mic-off' : 'mic'} label={muted ? 'فتح الميكروفون' : 'كتم الميكروفون'} onPress={() => void toggleMute()} />
            <CallControl danger icon="call" label="إنهاء الصوت" onPress={() => void endCall()} />
          </View>
        ) : null}
      </View>

      {safetyWarning ? <AppCard style={styles.safety}><Ionicons color={colors.danger} name="warning-outline" size={23} /><AppText color={colors.danger} style={styles.flex}>{safetyWarning}</AppText></AppCard> : null}
      {voiceError ? <AppCard style={styles.warning}><AppText color={colors.warning}>{voiceError}</AppText></AppCard> : null}
      {error ? <AppCard style={styles.error}><AppText color={colors.danger}>{error}</AppText><AppButton compact onPress={() => void recoverCall()} title={hasFailedTurn ? 'حاول نفس الدور تاني' : 'حاول تاني'} variant="outline" /></AppCard> : null}

      {readyForReview ? (
        <AppCard style={styles.reviewCard}>
          <Ionicons color={colors.success} name="checkmark-circle" size={38} />
          <AppText style={styles.center} variant="heading">تمام، كده خلصنا الأسئلة</AppText>
          <AppText color={colors.textSecondary} style={styles.center}>راجع المعلومات وعدّل أي حاجة قبل التأكيد النهائي.</AppText>
          <AppButton onPress={openReview} title="مراجعة المعلومات" />
        </AppCard>
      ) : (!callActive || callState === 'error' || callState === 'paused') ? (
        <AppCard style={styles.textFallback}>
          <AppText variant="label">بديل نصي لو الصوت أو الشبكة مش متاحين</AppText>
          <TextInput multiline onChangeText={setTextInput} placeholder="اكتب إجابتك هنا…" placeholderTextColor={colors.inkMuted} style={styles.textArea} textAlign="right" value={textInput} />
          <AppButton disabled={!textInput.trim() || busy || messageBusy} onPress={() => void submitText()} title="إرسال الإجابة" />
        </AppCard>
      ) : null}
    </Screen>
  );
}

function CallControl({ icon, label, onPress, danger }: { icon: 'mic' | 'mic-off' | 'call'; label: string; onPress: () => void; danger?: boolean }) {
  return (
    <View style={styles.controlGroup}>
      <Pressable accessibilityLabel={label} accessibilityRole="button" onPress={onPress} style={[styles.control, danger && styles.endControl]}>
        <Ionicons color={colors.white} name={icon} size={26} />
      </Pressable>
      <AppText color={colors.textSecondary} style={styles.center} variant="caption">{label}</AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flexGrow: 1, paddingBottom: spacing.xl },
  topRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: spacing.md },
  identity: { flex: 1, alignItems: 'flex-end' },
  callScene: { flexGrow: 1, minHeight: 450, alignItems: 'center', gap: spacing.md, paddingVertical: spacing.lg, backgroundColor: colors.white },
  callActions: { width: '100%', flexDirection: 'row-reverse', justifyContent: 'center', gap: spacing.xl },
  controlGroup: { minWidth: 104, alignItems: 'center', gap: spacing.sm },
  control: { width: 64, height: 64, borderRadius: radii.icon, backgroundColor: colors.assistantMid, alignItems: 'center', justifyContent: 'center' },
  endControl: { backgroundColor: colors.danger },
  textFallback: { gap: spacing.md },
  textArea: { minHeight: 90, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, padding: spacing.md, color: colors.text, fontFamily: fonts.regular, writingDirection: 'rtl', backgroundColor: colors.inputSurface },
  center: { textAlign: 'center' },
  flex: { flex: 1 },
  warning: { backgroundColor: colors.warningSoft, borderColor: colors.warning },
  error: { backgroundColor: colors.dangerSoft, borderColor: colors.danger },
  safety: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md, backgroundColor: colors.dangerSoft, borderColor: colors.danger },
  reviewCard: { alignItems: 'center', gap: spacing.md, backgroundColor: colors.successSoft, borderColor: colors.success },
});
