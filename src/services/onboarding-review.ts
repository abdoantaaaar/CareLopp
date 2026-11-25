import type { OnboardingSession } from './api-client';

export type FactStatus = 'reported' | 'denied' | 'unknown' | 'declined';
export type Fact = { status: FactStatus; values: string[]; mentioned: boolean; evidence: string[]; uncertainty: boolean; source: 'patient_reported'; clinical_verification: 'unverified' };
export type DraftFact = { status: FactStatus; text: string };
export const initialFieldDefinitions = [
  ['chief_complaint', 'الشكوى الرئيسية'], ['symptoms', 'الأعراض'], ['symptom_duration', 'مدة الأعراض'],
  ['symptom_progress', 'تطور الأعراض'], ['chronic_conditions', 'الأمراض المزمنة'],
  ['current_medications', 'الأدوية الحالية'], ['medication_allergies', 'حساسية الأدوية'],
] as const;
export const followUpFieldDefinitions = [
  ['new_symptoms', 'أعراض جديدة'], ['symptom_progress', 'تطور الأعراض'], ['test_completion', 'إجراء الفحوصات'],
  ['medication_adherence', 'الالتزام بالعلاج'], ['instruction_difficulties', 'أي صعوبة في التعليمات'],
  ['follow_up_attendance', 'المتابعة مع الطبيب'], ['additional_concerns', 'أي مخاوف أو ملاحظات إضافية'],
] as const;

export function asFact(value: unknown): Fact {
  return value && typeof value === 'object' ? value as Fact : { status: 'unknown', values: [], mentioned: false, evidence: [], uncertainty: false, source: 'patient_reported', clinical_verification: 'unverified' };
}
export function splitValues(value: string) { return value.split(/[،,\n]/).map((item) => item.trim()).filter(Boolean); }
export function buildFact(draft: DraftFact, original: Fact): Fact {
  if (draft.status === original.status && draft.text === original.values.join('، ')) return original;
  if (draft.status === 'unknown') return { ...original, status: 'unknown', values: [], mentioned: false, evidence: [] };
  if (draft.status === 'declined') return { ...original, status: 'declined', values: [], mentioned: false, evidence: ['فضّل المريض عدم الإجابة أثناء المراجعة'] };
  if (draft.status === 'denied') return { ...original, status: 'denied', values: [], mentioned: true, evidence: ['نفى المريض المعلومة أثناء المراجعة'] };
  const values = splitValues(draft.text);
  if (!values.length) throw new Error('اكتب المعلومة أو اختار «مش معروف».');
  return { ...original, status: 'reported', values, mentioned: true, evidence: values };
}

function mentionedThisCall(evidence: string[], session: OnboardingSession) {
  return evidence.some((quote) => quote && session.turns.some((turn) => turn.patient_message.includes(quote)));
}
export function reviewFields(session: OnboardingSession): readonly (readonly [string, string])[] {
  if (session.conversation_type !== 'followup') return initialFieldDefinitions;
  const currentKeys: Set<string> = new Set(followUpFieldDefinitions.map(([key]) => key));
  return [...followUpFieldDefinitions, ...initialFieldDefinitions.filter(([key]) => !currentKeys.has(key) && mentionedThisCall(asFact(session.draft_story[key]).evidence, session))];
}
export function reviewDoctorInformation(session: OnboardingSession) {
  const doctor = session.draft_story.doctor_reported as { evidence?: string[] } | undefined;
  return session.conversation_type !== 'followup' || mentionedThisCall(doctor?.evidence ?? [], session);
}
