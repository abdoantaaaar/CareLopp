import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { DoctorVoiceCall } from '@/components/doctor-voice-call';
import { DoctorDocumentViewer, type DoctorDocumentAttachment } from '@/components/doctor-document-viewer';
import { FloatingAssistant } from '@/components/floating-assistant';
import { AppButton } from '@/components/ui/app-button';
import { AppCard } from '@/components/ui/app-card';
import { AppText } from '@/components/ui/app-text';
import { Screen } from '@/components/ui/screen';
import type { AssistantConversationTurn, AssistantReply, DoctorFollowUpProposal } from '@/services/assistant-service';
import { getCasualAssistantReply } from '@/services/assistant-conversation';
import { apiClient, authTokenStore } from '@/services/api-client';
import { openProtectedDocument } from '@/services/protected-document';
import { useDemo } from '@/state/demo-context';
import { colors, radii, spacing } from '@/theme';

type Attachment = NonNullable<AssistantReply['attachments']>[number];

export default function DoctorHomeScreen() {
  const { state, logout } = useDemo();
  const [activePatientId, setActivePatientId] = useState<string | null>(null);
  const [voiceAttachments, setVoiceAttachments] = useState<Attachment[]>([]);
  const [documentsToOpen, setDocumentsToOpen] = useState<DoctorDocumentAttachment[]>([]);
  const [voiceFollowUpProposal, setVoiceFollowUpProposal] = useState<DoctorFollowUpProposal | null>(null);
  const [voiceFollowUpBusy, setVoiceFollowUpBusy] = useState(false);
  const [voiceFollowUpError, setVoiceFollowUpError] = useState('');
  const activePatient = state.patients.find((item) => item.id === activePatientId);

  const answer = async (question: string, history: AssistantConversationTurn[]) => {
    const casual = getCasualAssistantReply(question, 'doctor', 'دكتور');
    if (casual) return { text: casual };
    const token = await authTokenStore.get();
    if (!token) throw new Error('انتهت جلسة الدخول.');
    const response = await apiClient.answerDoctorQuestion(token, question, activePatientId, history);
    if (response.patient_id && response.patient_id !== activePatientId) setActivePatientId(response.patient_id);
    const attachments = (response.attachments ?? []).map((item) => ({
      id: item.document_id,
      filename: item.filename,
      mimeType: item.mime_type,
      patientId: item.patient_id,
      prescriptionId: item.prescription_id,
      side: item.side,
    }));
    const action = response.ui_actions?.find((item) => item.type === 'open_document');
    const target = action ? attachments.find((item) => item.id === action.document_id) : undefined;
    if (target) setDocumentsToOpen(target.prescriptionId
      ? attachments.filter((item) => item.prescriptionId === target.prescriptionId)
      : [target]);
    return {
      text: response.answer,
      choices: (response.patient_choices ?? []).map((item) => ({ id: item.patient_id, label: item.name, description: item.phone || 'بدون هاتف' })),
      sourceVisits: response.sources.map((source) => ({
        id: source.report_id ?? source.visit_id,
        label: source.source === 'confirmed_patient_report' ? 'تقرير مريض — غير متحقق طبيًا' : source.source === 'visit_metadata' ? 'بيانات موعد الزيارة' : 'زيارة معتمدة',
        date: source.visit_date,
        patientId: response.patient_id ?? activePatientId ?? undefined,
      })),
      attachments,
      uiActions: (response.ui_actions ?? []).map((item) => ({ type: item.type, documentId: item.document_id, presentation: item.presentation })),
      followUpProposal: response.proposed_followup ? {
        patientId: response.proposed_followup.patient_id,
        patientName: response.proposed_followup.patient_name,
        sourceReportId: response.proposed_followup.source_report_id,
        dueAt: response.proposed_followup.due_at,
        delayMinutes: response.proposed_followup.delay_minutes,
      } : undefined,
    };
  };

  const handleVoiceDocumentActions = (actions: { type: 'open_document'; document_id: string; presentation: 'modal' }[], attachments: DoctorDocumentAttachment[]) => {
    const action = actions.find((item) => item.type === 'open_document');
    const target = action ? attachments.find((item) => item.id === action.document_id) : undefined;
    if (target) setDocumentsToOpen(target.prescriptionId
      ? attachments.filter((item) => item.prescriptionId === target.prescriptionId)
      : [target]);
  };

  const confirmFollowUp = async (proposal: DoctorFollowUpProposal) => {
    const token = await authTokenStore.get();
    if (!token) throw new Error('انتهت جلسة الدخول.');
    const result = await apiClient.confirmDoctorFollowUp(token, proposal.sourceReportId, proposal.delayMinutes);
    setVoiceFollowUpProposal(null);
    setVoiceFollowUpError('');
    return result.message;
  };

  const confirmVoiceFollowUp = async () => {
    if (!voiceFollowUpProposal || voiceFollowUpBusy) return;
    setVoiceFollowUpBusy(true);
    try {
      await confirmFollowUp(voiceFollowUpProposal);
    } catch (error) {
      setVoiceFollowUpError(error instanceof Error ? error.message : 'تعذر حفظ موعد المتابعة. حاول مرة أخرى.');
    } finally {
      setVoiceFollowUpBusy(false);
    }
  };

  const openAttachment = async (attachment: { id: string; filename: string; prescriptionId?: string | null; side?: string | null }) => {
    const token = await authTokenStore.get();
    if (!token) throw new Error('انتهت جلسة الدخول.');
    const url = attachment.prescriptionId && attachment.side
      ? apiClient.doctorPrescriptionImageUrl(attachment.prescriptionId, attachment.side)
      : apiClient.doctorDocumentUrl(attachment.id);
    await openProtectedDocument(url, token, attachment.filename);
  };

  return (
    <Screen backgroundColor={colors.white} contentStyle={styles.screen} footer={(
      <FloatingAssistant
        contextLabel={activePatient?.name}
        displayName="دكتور"
        onAttachmentPress={(attachment) => { void openAttachment(attachment); }}
        onChoiceSelect={(choice) => {
          setActivePatientId(choice.id);
          return `تم اختيار ${choice.label}. اسألني عن معلوماته المصرح بها.`;
        }}
        onClearContext={() => setActivePatientId(null)}
        onSourcePress={(source) => source.patientId && router.push({ pathname: '/doctor/patient/[id]', params: { id: source.patientId } })}
        onTextSubmit={answer}
        onFollowUpConfirm={confirmFollowUp}
        role="doctor"
      />
    )}>
      <View style={styles.header}>
        <AppButton compact icon="log-out-outline" onPress={() => void logout()} title="تسجيل الخروج" variant="outline" />
        <View style={styles.heading}>
          <AppText variant="title">CareLoop</AppText>
        </View>
      </View>

      <View style={styles.voiceScene}>
        <View style={styles.workspaceHeader}>
          <View style={styles.workspaceCopy}>
            <AppText variant="heading">مساعدك الصوتي</AppText>
          </View>
          <Ionicons color={colors.primary} name="mic-outline" size={28} />
        </View>
        <DoctorVoiceCall centered onAttachments={setVoiceAttachments} onDocumentActions={handleVoiceDocumentActions} onFollowUpProposal={(proposal) => { setVoiceFollowUpProposal(proposal); setVoiceFollowUpError(''); }} onPatientResolved={setActivePatientId} patientId={activePatientId} />
        {voiceAttachments.length ? <View style={styles.attachments}><AppText color={colors.textSecondary} variant="caption">مرفقات من الرد</AppText>{voiceAttachments.map((attachment) => <Pressable key={attachment.id} onPress={() => { void openAttachment(attachment); }} style={styles.attachment}><Ionicons color={colors.primary} name="document-attach-outline" size={17} /><AppText color={colors.text} variant="caption">{attachment.filename}</AppText></Pressable>)}</View> : null}
      </View>
      {voiceFollowUpProposal ? (
        <AppCard blur style={styles.followUpCard}>
          <AppText variant="heading">تأكيد متابعة صوتية جديدة</AppText>
          <AppText color={colors.textSecondary} style={styles.followUpText}>للمريض: {voiceFollowUpProposal.patientName} · بعد {formatDelay(voiceFollowUpProposal.delayMinutes)}. هيظهر له إشعار داخل التطبيق، ويقدر يبدأ مكالمة المتابعة عند حلول الموعد.</AppText>
          {voiceFollowUpError ? <AppText color={colors.danger} style={styles.followUpText}>{voiceFollowUpError}</AppText> : null}
          <View style={styles.followUpActions}>
            <AppButton disabled={voiceFollowUpBusy} loading={voiceFollowUpBusy} onPress={() => void confirmVoiceFollowUp()} title="تأكيد الجدولة" />
            <AppButton disabled={voiceFollowUpBusy} onPress={() => { setVoiceFollowUpProposal(null); setVoiceFollowUpError(''); }} title="إلغاء" variant="outline" />
          </View>
        </AppCard>
      ) : null}
      <DoctorDocumentViewer key={documentsToOpen.map((item) => item.id).join(':') || 'closed'} attachments={documentsToOpen} onClose={() => setDocumentsToOpen([])} />
    </Screen>
  );
}

function formatDelay(minutes: number) {
  if (minutes % 1440 === 0) return `${minutes / 1440} يوم`;
  if (minutes % 60 === 0) return `${minutes / 60} ساعة`;
  return `${minutes} دقيقة`;
}

const styles = StyleSheet.create({
  screen: { flexGrow: 1, paddingBottom: spacing.xl },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  heading: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  workspaceHeader: { width: '100%', flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.md },
  workspaceCopy: { flex: 1, alignItems: 'flex-end', gap: spacing.xs },
  voiceScene: { flexGrow: 1, flexBasis: 0, gap: spacing.md, paddingTop: spacing.md, backgroundColor: colors.white, alignItems: 'center' },
  attachments: { width: '100%', gap: spacing.xs, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: spacing.sm },
  attachment: { minHeight: 42, flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.xs, paddingHorizontal: spacing.sm, borderRadius: radii.sm, backgroundColor: colors.background },
  followUpCard: { gap: spacing.sm, borderColor: colors.primary },
  followUpText: { textAlign: 'right', lineHeight: 24 },
  followUpActions: { flexDirection: 'row-reverse', gap: spacing.sm },
});
