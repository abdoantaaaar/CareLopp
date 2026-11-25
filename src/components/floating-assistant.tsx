import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import type { AssistantChoice, AssistantConversationTurn, AssistantReply, DoctorFollowUpProposal } from '@/services/assistant-service';
import { colors, radii, shadows, spacing } from '@/theme';
import type { UserRole } from '@/types';
import { AssistantHero } from './assistant-hero';
import { GlassSurface } from './ui/glass-surface';
import { AppText } from './ui/app-text';

type SourceVisit = NonNullable<AssistantReply['sourceVisits']>[number];

interface FloatingAssistantProps {
  role: UserRole;
  displayName: string;
  contextLabel?: string;
  onClearContext?: () => void;
  onChoiceSelect?: (choice: AssistantChoice) => string | void;
  onTextSubmit: (text: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onVoiceSubmit?: (uri: string, history: AssistantConversationTurn[]) => Promise<AssistantReply>;
  onSourcePress?: (source: SourceVisit) => void;
  onAttachmentPress?: (attachment: NonNullable<AssistantReply['attachments']>[number]) => void;
  onFollowUpConfirm?: (proposal: DoctorFollowUpProposal) => Promise<string>;
}

export function FloatingAssistant({ role, displayName, contextLabel, onChoiceSelect, onClearContext, onTextSubmit, onVoiceSubmit, onSourcePress, onAttachmentPress, onFollowUpConfirm }: FloatingAssistantProps) {
  const [visible, setVisible] = useState(false);

  return (
    <>
      <View pointerEvents="box-none" style={styles.launcher}>
        <Pressable accessibilityLabel="فتح مساعد CareLoop" accessibilityHint="جرّب اسألني — يفتح الشات" accessibilityRole="button" onPress={() => setVisible(true)} style={({ pressed }) => [styles.trigger, pressed && styles.pressed]}>
          <Ionicons color={colors.white} name="chatbubble-ellipses-outline" size={26} />
        </Pressable>
        <View pointerEvents="none" style={styles.hint}>
          <AppText color={colors.primary} variant="caption">جرّب اسألني</AppText>
        </View>
      </View>

      <Modal animationType="fade" onRequestClose={() => setVisible(false)} transparent visible={visible}>
        <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={styles.modalRoot}>
          <Pressable accessibilityLabel="إغلاق المساعد" onPress={() => setVisible(false)} style={styles.backdrop} />
          <GlassSurface tone="primary" style={styles.sheet}>
            <SafeAreaView edges={['bottom']} style={styles.sheetContent}>
              <View style={styles.sheetHandle} />
              <Pressable accessibilityLabel="إغلاق" onPress={() => setVisible(false)} style={styles.closeButton}>
                <Ionicons color={colors.textSecondary} name="close" size={22} />
              </Pressable>
              <AssistantHero
                contextLabel={contextLabel}
                displayName={displayName}
                onChoiceSelect={onChoiceSelect}
                onClearContext={onClearContext}
                onSourcePress={(source) => {
                  setVisible(false);
                  onSourcePress?.(source);
                }}
                onAttachmentPress={onAttachmentPress}
                onFollowUpConfirm={onFollowUpConfirm}
                onTextSubmit={onTextSubmit}
                onVoiceSubmit={onVoiceSubmit}
                role={role}
              />
            </SafeAreaView>
          </GlassSurface>
        </KeyboardAvoidingView>
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  launcher: { position: 'absolute', left: spacing.lg, bottom: 120, flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  trigger: { width: 58, height: 58, borderRadius: 29, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.primary, borderWidth: 1, borderColor: colors.primaryDark, ...shadows.card },
  hint: { paddingHorizontal: spacing.md, paddingVertical: spacing.sm, borderRadius: 12, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, ...shadows.card },
  modalRoot: { flex: 1, justifyContent: 'flex-end' },
  backdrop: { position: 'absolute', inset: 0, backgroundColor: 'rgba(1, 8, 30, 0.72)' },
  sheet: { height: '82%', maxHeight: 720, width: '100%', paddingHorizontal: spacing.lg, paddingTop: spacing.xl, paddingBottom: spacing.sm, borderTopLeftRadius: radii.xl, borderTopRightRadius: radii.xl, backgroundColor: colors.background, borderWidth: 1, borderColor: colors.border },
  sheetContent: { flex: 1 },
  sheetHandle: { position: 'absolute', top: spacing.sm, alignSelf: 'center', width: 44, height: 4, borderRadius: 2, backgroundColor: colors.border },
  closeButton: { position: 'absolute', zIndex: 2, left: spacing.lg, top: spacing.lg, width: 38, height: 38, borderRadius: radii.button, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
  pressed: { opacity: 0.78, transform: [{ scale: 0.98 }] },
});
