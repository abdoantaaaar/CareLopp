import Ionicons from '@expo/vector-icons/Ionicons';
import { router, type Href, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import { apiClient, authTokenStore, type OnboardingSession } from '@/services/api-client';
import { dismissOnboardingPrompt } from '@/services/onboarding-prompt-session';
import { asFact, buildFact, splitValues, reviewFields, reviewDoctorInformation, type FactStatus, type DraftFact } from '@/services/onboarding-review';
import { useDemo } from '@/state/demo-context';
import { colors, fonts, radii, spacing } from '@/theme';

const statusLabels: Record<FactStatus, string> = {
  reported: 'ذكرتها', denied: 'نفيتها', unknown: 'مش معروف', declined: 'أفضل عدم الإجابة',
};

export default function OnboardingReviewScreen() {
  const { sessionId } = useLocalSearchParams<{ sessionId?: string }>();
  const { state } = useDemo();
  const accountId = state.currentUser?.id ?? '';
  const [session, setSession] = useState<OnboardingSession | null>(null);
  const [facts, setFacts] = useState<Record<string, DraftFact>>({});
  const [doctorInstructions, setDoctorInstructions] = useState('');
  const [followUp, setFollowUp] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [completionMessage, setCompletionMessage] = useState('');

  useEffect(() => {
    let active = true;
    void authTokenStore.get()
      .then((token) => {
        if (!token) throw new Error('انتهت جلسة الدخول.');
        return apiClient.onboardingSession(token, sessionId);
      })
      .then((result) => {
        if (!active) return;
        setSession(result);
        const nextFacts: Record<string, DraftFact> = {};
        const definitions = reviewFields(result);
        for (const [key] of definitions) {
          const fact = asFact(result.draft_story[key]);
          nextFacts[key] = { status: fact.status, text: fact.values.join('، ') };
        }
        const doctor = (result.draft_story.doctor_reported ?? {}) as { statements?: string[]; follow_up_instructions?: string[] };
        setFacts(nextFacts);
        setDoctorInstructions((doctor.statements ?? []).join('، '));
        setFollowUp((doctor.follow_up_instructions ?? []).join('، '));
      })
      .catch((reason) => {
        if (active) setError(reason instanceof Error ? reason.message : 'تعذر تحميل المراجعة.');
      });
    return () => { active = false; };
  }, [sessionId]);

  const canConfirm = useMemo(() => session?.status === 'ready_for_review' && !saving, [session?.status, saving]);
  const updateFact = (key: string, update: Partial<DraftFact>) => {
    setFacts((current) => ({ ...current, [key]: { ...current[key], ...update } }));
  };

  const confirm = async () => {
    if (!session) return;
    setSaving(true);
    setError('');
    try {
      const finalStory = { ...session.draft_story };
      const definitions = reviewFields(session);
      for (const [key] of definitions) finalStory[key] = buildFact(facts[key], asFact(session.draft_story[key]));
      const originalDoctor = (session.draft_story.doctor_reported ?? {}) as Record<string, unknown>;
      const statements = splitValues(doctorInstructions);
      const followUpInstructions = splitValues(followUp);
      const previousEvidence = Array.isArray(originalDoctor.evidence) ? originalDoctor.evidence as string[] : [];
      if (reviewDoctorInformation(session)) {
        finalStory.doctor_reported = {
          ...originalDoctor,
          status: statements.length || followUpInstructions.length ? 'reported' : originalDoctor.status ?? 'unknown',
          statements,
          follow_up_instructions: followUpInstructions,
          evidence: Array.from(new Set([...previousEvidence, ...statements, ...followUpInstructions])),
          source: 'patient_reported', clinical_verification: 'unverified',
        };
      }
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const result = await apiClient.confirmOnboarding(token, {
        sessionId: session.session_id, finalStory, expectedUpdatedAt: session.updated_at,
      });
      dismissOnboardingPrompt(accountId);
      setCompletionMessage(result.completion_message);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'تعذر تأكيد المعلومات. حاول تاني.');
    } finally {
      setSaving(false);
    }
  };

  const continueLater = () => {
    dismissOnboardingPrompt(accountId);
    router.replace('/patient');
  };

  if (completionMessage) {
    return (
      <Screen contentStyle={styles.centered}>
        <View style={styles.successIcon}><Ionicons color={colors.success} name="checkmark-circle" size={72} /></View>
        <AppText style={styles.centerText} variant="title">تم تأكيد معلوماتك</AppText>
        <AppText color={colors.textSecondary} style={styles.centerText}>{completionMessage}</AppText>
        <AppCard style={styles.notice}>
          <AppText color={colors.textSecondary}>المعلومات محفوظة كحكاية من المريض وغير مراجعة طبيًا، ومش بتغيّر تعليمات الدكتور المعتمدة.</AppText>
        </AppCard>
        <AppButton icon="home-outline" onPress={() => router.replace('/patient')} title="الدخول للصفحة الرئيسية" />
      </Screen>
    );
  }

  return (
    <Screen>
      <View style={styles.heading}>
        <Ionicons color={colors.primary} name="document-text-outline" size={32} />
        <View style={styles.flex}>
          {session?.conversation_type === 'followup' ? <AppText color={colors.primary} variant="label">مراجعة المتابعة الجديدة</AppText> : null}
          <AppText variant="title">{session?.conversation_type === 'followup' ? 'راجع اللي قلته في المتابعة' : 'راجع اللي حكيته'}</AppText>
          <AppText color={colors.textSecondary}>صحّح أي معلومة قبل التأكيد. كل البيانات دي من كلامك ولسه غير مراجعة طبيًا.</AppText>
        </View>
      </View>
      {!session && !error ? <ActivityIndicator color={colors.primary} size="large" /> : null}
      {error ? <AppCard style={styles.error}><AppText color={colors.danger}>{error}</AppText></AppCard> : null}
      {session ? (
        <View style={styles.list}>
          {reviewFields(session).map(([key, label]) => {
            const draft = facts[key] ?? { status: 'unknown' as const, text: '' };
            return (
              <AppCard key={key} style={styles.item}>
                <AppText variant="label">{label}</AppText>
                <View style={styles.statuses}>
                  {(Object.keys(statusLabels) as FactStatus[]).map((status) => (
                    <Pressable key={status} onPress={() => updateFact(key, { status })} style={[styles.statusChip, draft.status === status && styles.statusChipActive]}>
                      <AppText color={draft.status === status ? colors.white : colors.textSecondary} variant="caption">{statusLabels[status]}</AppText>
                    </Pressable>
                  ))}
                </View>
                {draft.status === 'reported' ? (
                  <TextInput multiline onChangeText={(text) => updateFact(key, { text })} placeholder="اكتب المعلومة زي ما حصلت معاك" placeholderTextColor={colors.inkMuted} style={styles.input} textAlign="right" value={draft.text} />
                ) : null}
              </AppCard>
            );
          })}
          {reviewDoctorInformation(session) ? <AppCard style={styles.item}>
            <AppText variant="label">تعليمات الدكتور زي ما أنت فاكرها</AppText>
            <TextInput multiline onChangeText={setDoctorInstructions} placeholder="سيبها فاضية لو مش فاكر" placeholderTextColor={colors.inkMuted} style={styles.input} textAlign="right" value={doctorInstructions} />
            <AppText variant="label">المتابعة اللي اتقالت لك</AppText>
            <TextInput multiline onChangeText={setFollowUp} placeholder="مثال: أرجع بعد أسبوع" placeholderTextColor={colors.inkMuted} style={styles.input} textAlign="right" value={followUp} />
          </AppCard> : null}
          <AppCard style={styles.notice}>
            <AppText color={colors.warning}>بتأكيدك، بنحفظ نسخة المريض فقط. ده مش تشخيص ولا وصفة، ومش بيستبدل كلام الدكتور أو السجل الطبي المعتمد.</AppText>
          </AppCard>
          {session.status !== 'ready_for_review' ? <AppCard style={styles.error}><AppText color={colors.danger}>الجلسة لسه مش جاهزة للتأكيد. ارجع للمحادثة وكمل الأسئلة الأول.</AppText></AppCard> : null}
          <AppButton disabled={!canConfirm} icon="checkmark-circle-outline" loading={saving} onPress={() => void confirm()} title="تأكيد وحفظ المعلومات" />
          <AppButton onPress={() => router.replace({ pathname: '/patient/onboarding/conversation', params: { sessionId: session.session_id } } as Href)} title="الرجوع للمحادثة" variant="outline" />
          <AppButton onPress={continueLater} title="أكمل بعدين" variant="ghost" />
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  heading: { flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  flex: { flex: 1, alignItems: 'flex-end' },
  list: { gap: spacing.md },
  item: { alignItems: 'stretch', gap: spacing.sm },
  statuses: { flexDirection: 'row-reverse', flexWrap: 'wrap', gap: spacing.xs },
  statusChip: { paddingHorizontal: spacing.md, paddingVertical: spacing.sm, borderRadius: radii.pill, backgroundColor: colors.secondarySoft, borderWidth: 1, borderColor: colors.border },
  statusChipActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  input: { minHeight: 52, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, color: colors.text, backgroundColor: colors.inputSurface, fontFamily: fonts.regular, writingDirection: 'rtl' },
  notice: { backgroundColor: colors.warningSoft, borderColor: colors.warning },
  error: { backgroundColor: colors.dangerSoft, borderColor: colors.danger },
  centered: { flexGrow: 1, justifyContent: 'center' },
  successIcon: { alignItems: 'center' },
  centerText: { textAlign: 'center' },
});
