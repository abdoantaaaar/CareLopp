import type { DemoState, UserRole } from '@/types';

export type AssistantAction =
  | { type: 'open_patient'; patientId: string }
  | { type: 'open_schedule' }
  | { type: 'open_plan' };

export interface AssistantConversationTurn {
  role: 'user' | 'assistant';
  content: string;
}

/** Match the API's bounded conversational context without changing visible messages. */
export function boundedAssistantHistory(history: AssistantConversationTurn[]): AssistantConversationTurn[] {
  return history.filter((turn) => turn.content.trim()).slice(-8).map((turn) => ({ ...turn, content: turn.content.slice(0, 1000) }));
}

export interface AssistantChoice {
  id: string;
  label: string;
  description?: string;
}

export interface DoctorFollowUpProposal {
  patientId: string;
  patientName: string;
  sourceReportId: string;
  dueAt: string;
  delayMinutes: number;
}

export interface AssistantReply {
  text: string;
  transcript?: string;
  audioUrl?: string;
  source?: string;
  sourceVisits?: { id: string; label: string; date?: string | null; patientId?: string }[];
  choices?: AssistantChoice[];
  attachments?: { id: string; filename: string; mimeType: string; patientId: string; prescriptionId?: string | null; side?: string | null }[];
  uiActions?: { type: 'open_document'; documentId: string; presentation: 'modal' }[];
  followUpProposal?: DoctorFollowUpProposal;
  patientId?: string | null;
  action?: AssistantAction;
}

export interface AssistantTextRequest {
  role: UserRole;
  text: string;
  state: DemoState;
  activePatientId: string;
}

/** UI contract for grounded text and protected one-turn voice answers. */
export interface AssistantService {
  sendText(request: AssistantTextRequest): Promise<AssistantReply>;
  sendAudio(uri: string): Promise<AssistantReply>;
}
