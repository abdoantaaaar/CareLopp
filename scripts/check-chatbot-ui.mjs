import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const assistant = read('src/components/assistant-hero.tsx');
const floating = read('src/components/floating-assistant.tsx');
const patient = read('src/app/patient/(tabs)/index.tsx');
const doctor = read('src/app/doctor/(tabs)/index.tsx');
const login = read('src/app/index.tsx');
const conversation = read('src/services/assistant-conversation.ts');
const prescriptionCard = read('src/components/prescription-card.tsx');

for (const forbidden of ['speechService', 'expo-speech', 'AIOrb', 'LinearGradient', 'mic-outline']) {
  assert.equal(
    assistant.includes(forbidden),
    false,
    `Chatbot must not contain voice/decorative dependency: ${forbidden}`,
  );
}

assert.match(assistant, /اكتب سؤالك هنا/);
assert.match(assistant, /CareLoop/);
assert.match(assistant, /يعرض معلومات مصرح بها فقط/);
assert.match(assistant, /لا يقدم تشخيصًا/);
assert.match(assistant, /submittingRef/);
assert.equal(assistant.includes('suggestions'), false);
assert.equal(assistant.includes('styles.chip'), false);
assert.match(floating, /<Modal/);
assert.match(floating, /جرّب اسألني/);
// Patients use only clinical onboarding/follow-up voice flows; no general assistant is mounted here.
assert.equal(patient.includes('<FloatingAssistant'), false);
assert.match(doctor, /<FloatingAssistant/);
assert.equal(patient.includes('<AssistantHero'), false);
assert.equal(doctor.includes('<AssistantHero'), false);
assert.equal(doctor.includes('assistantPatient'), false);
assert.match(doctor, /activePatientId/);
assert.match(doctor, /activePatient/);
assert.match(doctor, /setActivePatientId/);
assert.match(doctor, /answerDoctorQuestion\(token, question, activePatientId, history\)/);
assert.match(assistant, /slice\(-8\)/);
assert.match(assistant, /onClearContext/);
assert.match(assistant, /message\.choices/);
assert.match(assistant, /selectChoice/);
assert.match(floating, /onChoiceSelect/);
assert.match(doctor, /patient_choices/);
assert.equal(doctor.includes('todayAppointments'), false);
assert.equal(doctor.includes('/doctor/session'), false);
assert.equal(doctor.includes('DevToolsMenu'), false);
assert.match(conversation, /findMentionedPatients/);
assert.match(conversation, /getCasualAssistantReply/);
assert.equal(login.includes('دخول آمن'), false);
assert.equal(login.includes('تجربة حسب الحساب'), false);
assert.equal(login.includes('بيانات الدخول مشفرة'), false);
assert.match(prescriptionCard, /لم يتم تحليلها آليًا/);
assert.equal(doctor.includes('visiblePatients'), false);
assert.equal(doctor.includes('patient-card'), false);
assert.equal(patient.includes('source.visit_id.slice'), false);
assert.equal(doctor.includes('source.visit_id.slice'), false);

console.log('CHATBOT_UI_STATIC_CHECK=PASS');
