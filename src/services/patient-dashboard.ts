import type {
  OnboardingStatusResponse,
  PatientFollowUpOpportunity,
  PatientTimelineEvent,
} from './api-client';

export type PatientDashboardAction =
  | { kind: 'review'; sessionId: string | null }
  | { kind: 'resume_initial' }
  | { kind: 'start_initial' }
  | { kind: 'followup_due'; opportunity: PatientFollowUpOpportunity }
  | { kind: 'followup_scheduled'; opportunity: PatientFollowUpOpportunity }
  | { kind: 'followup_completed'; report: PatientTimelineEvent | null }
  | { kind: 'no_followup' };

export function initialCallDestination(onboarding: OnboardingStatusResponse, timeline: PatientTimelineEvent[] = []) {
  const action = selectPatientDashboardAction(onboarding, [], timeline);
  if (action.kind === 'review') {
    return { pathname: '/patient/onboarding/review' as const, params: action.sessionId ? { sessionId: action.sessionId } : {} };
  }
  if (action.kind === 'start_initial' || action.kind === 'resume_initial') {
    return {
      pathname: '/patient/onboarding/conversation' as const,
      params: { entry: 'initial', ...(onboarding.session_id ? { sessionId: onboarding.session_id } : {}) },
    };
  }
  return null;
}

export function selectPatientDashboardAction(
  onboarding: OnboardingStatusResponse,
  followUps: PatientFollowUpOpportunity[],
  timeline: PatientTimelineEvent[],
): PatientDashboardAction {
  if (onboarding.ready_for_review || onboarding.status === 'ready_for_review') {
    return { kind: 'review', sessionId: onboarding.session_id };
  }

  const hasConfirmedReport = timeline.some((event) => event.event_type === 'initial_report' || event.event_type === 'followup_report');
  const hasCompletedInitial = hasConfirmedReport || onboarding.status === 'completed';
  if (!hasCompletedInitial) {
    return onboarding.has_session || onboarding.status === 'in_progress'
      ? { kind: 'resume_initial' }
      : { kind: 'start_initial' };
  }

  const nextFollowUp = followUps
    .filter((item) => item.status !== 'completed' && item.status !== 'skipped')
    .sort((a, b) => dueTime(a) - dueTime(b))[0];

  if (nextFollowUp?.available || nextFollowUp?.status === 'in_progress') {
    return { kind: 'followup_due', opportunity: nextFollowUp };
  }
  if (nextFollowUp) return { kind: 'followup_scheduled', opportunity: nextFollowUp };

  const completedFollowUp = followUps
    .filter((item) => item.status === 'completed')
    .sort((a, b) => dueTime(b) - dueTime(a))[0];
  if (completedFollowUp) {
    return {
      kind: 'followup_completed',
      report: timeline.find((event) => event.event_type === 'followup_report') ?? null,
    };
  }

  return { kind: 'no_followup' };
}

function dueTime(item: PatientFollowUpOpportunity) {
  const time = new Date(item.effective_due_at).getTime();
  return Number.isFinite(time) ? time : Number.MAX_SAFE_INTEGER;
}
