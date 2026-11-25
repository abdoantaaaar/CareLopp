import type { AssistantChoice, AssistantConversationTurn, AssistantReply } from '@/services/assistant-service';
import { useState } from 'react';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, View } from 'react-native';
import { AppCard } from '@/components/ui/app-card';
import { AssistantHero } from '@/components/assistant-hero';
import { DoctorVoiceCall } from '@/components/doctor-voice-call';
import { AppText } from '@/components/ui/app-text';
import { colors, radii, spacing } from '@/theme';

type SourceVisit = NonNullable<AssistantReply['sourceVisits']>[number];
type Attachment = NonNullable<AssistantReply['attachments']>[number];

interface DoctorAssistantPanelProps {
  displayName: string;
  patientId?: string | null;
  contextLabel?: string;
  onTextSubmit: (text: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onVoiceSubmit?: (uri: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onChoiceSelect?: (choice: AssistantChoice) => string | void;
  onClearContext?: () => void;
  onSourcePress?: (source: SourceVisit) => void;
  onAttachmentPress?: (attachment: Attachment) => void;
}

export function DoctorAssistantPanel(props: DoctorAssistantPanelProps) {
  const [voiceAttachments, setVoiceAttachments] = useState<NonNullable<AssistantReply['attachments']>>([]);
  return (
    <AppCard style={{ minHeight: 440, padding: 14 }}>
      <AppCard tone="navy" style={styles.voiceCard}>
        <DoctorVoiceCall patientId={props.patientId} onAttachments={setVoiceAttachments} />
      </AppCard>
      {voiceAttachments.length ? (
        <View style={styles.voiceDocuments}>
          <AppText color={colors.textSecondary} variant="caption">مرفقات من رد المكالمة</AppText>
          {voiceAttachments.map((attachment) => (
            <Pressable key={attachment.id} onPress={() => props.onAttachmentPress?.(attachment)} style={styles.voiceDocument}>
              <Ionicons color={colors.primary} name="document-attach-outline" size={17} />
              <AppText color={colors.primary} style={styles.voiceDocumentText} variant="caption">{attachment.filename}</AppText>
            </Pressable>
          ))}
        </View>
      ) : null}
      <AssistantHero {...props} role="doctor" />
    </AppCard>
  );
}

const styles = StyleSheet.create({
  voiceCard: { padding: spacing.md },
  voiceDocuments: { gap: spacing.xs, paddingTop: spacing.xs },
  voiceDocument: { minHeight: 38, flexDirection: 'row-reverse', alignItems: 'center', gap: spacing.xs, paddingHorizontal: spacing.sm, borderRadius: radii.sm, backgroundColor: colors.accentSoft },
  voiceDocumentText: { flex: 1, textAlign: 'right' },
});
