import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/services/patient-dashboard.ts', import.meta.url), 'utf8');
const output = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { selectPatientDashboardAction, initialCallDestination } = await import(`data:text/javascript;base64,${Buffer.from(output).toString('base64')}`);

const onboarding = (overrides = {}) => ({
  has_session: false,
  session_id: null,
  visit_id: null,
  status: null,
  stage: null,
  ready_for_review: false,
  ...overrides,
});
const followup = (overrides = {}) => ({
  id: 'synthetic-followup',
  visit_id: 'synthetic-visit',
  source_report_id: 'synthetic-report',
  interval_days: 3,
  due_at: '2026-11-13T10:00:00Z',
  effective_due_at: '2026-11-13T10:00:00Z',
  status: 'scheduled',
  available: false,
  active_session_id: null,
  completed_report_id: null,
  ...overrides,
});
const event = (event_type = 'initial_report') => ({
  event_id: 'synthetic-event',
  visit_id: 'synthetic-visit',
  event_type,
  occurred_at: '2026-11-12T10:00:00Z',
  title: 'تقرير تجريبي',
  summary: [],
  source: 'patient_reported',
  clinical_verification: 'unverified',
});

assert.equal(selectPatientDashboardAction(onboarding(), [], []).kind, 'start_initial');
assert.equal(selectPatientDashboardAction(onboarding(), [followup()], []).kind, 'start_initial', 'A timer must not replace the first call');
assert.equal(selectPatientDashboardAction(onboarding({ has_session: true, status: 'in_progress' }), [followup({ available: true })], []).kind, 'resume_initial');
assert.deepEqual(initialCallDestination(onboarding()), { pathname: '/patient/onboarding/conversation', params: { entry: 'initial' } });
assert.deepEqual(initialCallDestination(onboarding({ has_session: true, status: 'in_progress', session_id: 'existing-session' })), { pathname: '/patient/onboarding/conversation', params: { entry: 'initial', sessionId: 'existing-session' } });
assert.deepEqual(initialCallDestination(onboarding({ has_session: true, session_id: 'review-session', ready_for_review: true })), { pathname: '/patient/onboarding/review', params: { sessionId: 'review-session' } });
assert.equal(initialCallDestination(onboarding({ status: 'completed' })), null);
assert.equal(initialCallDestination(onboarding(), [event()]), null);
assert.equal(selectPatientDashboardAction(onboarding({ has_session: true, status: 'in_progress' }), [], []).kind, 'resume_initial');
assert.equal(selectPatientDashboardAction(onboarding({ has_session: true, session_id: 'synthetic-session', status: 'ready_for_review', ready_for_review: true }), [], []).kind, 'review');
assert.equal(selectPatientDashboardAction(onboarding({ status: 'completed' }), [followup({ available: true, status: 'available' })], []).kind, 'followup_due');
assert.equal(selectPatientDashboardAction(onboarding({ status: 'completed' }), [followup({ status: 'in_progress' })], []).kind, 'followup_due');
assert.equal(selectPatientDashboardAction(onboarding({ status: 'completed' }), [followup()], []).kind, 'followup_scheduled');
assert.equal(selectPatientDashboardAction(onboarding({ status: 'completed' }), [followup({ status: 'completed' })], [event('followup_report')]).kind, 'followup_completed');
assert.equal(selectPatientDashboardAction(onboarding({ status: 'completed' }), [followup({ status: 'skipped' })], [event()]).kind, 'no_followup');

const home = readFileSync(new URL('../src/app/patient/(tabs)/index.tsx', import.meta.url), 'utf8');
assert(!home.includes('FloatingAssistant'));
assert(!home.includes('AssistantHero'));
assert(home.includes('PatientHomeActionCard'));
const actionCard = readFileSync(new URL('../src/components/patient-home-action-card.tsx', import.meta.url), 'utf8');
assert(actionCard.includes('apiClient.onboardingStatus'));
assert(actionCard.includes('apiClient.patientFollowUps'));
assert(actionCard.includes('apiClient.patientTimeline'));
assert(actionCard.includes('apiClient.startPatientFollowUp'));
const testMode = readFileSync(new URL('../src/components/follow-up-test-mode.tsx', import.meta.url), 'utf8');
assert(testMode.includes('if (!clock?.enabled) return null;'));
assert(testMode.includes('apiClient.getDemoClock(token)'));

console.log('PATIENT_DASHBOARD_STATES=PASS');
console.log('PATIENT_GENERAL_ASSISTANT_HIDDEN=PASS');
console.log('PATIENT_CLINICAL_VOICE_AND_FOLLOWUP_WIRED=PASS');
console.log('FOLLOWUP_TEST_MODE_SERVER_GATED=PASS');
