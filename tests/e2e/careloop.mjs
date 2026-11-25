// Real browser -> isolated real FastAPI/SQLite. Only provider boundaries are mocked.
import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const { chromium } = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE_PATH).href);
const frontend = 'http://127.0.0.1:8084', backend = 'http://127.0.0.1:8821';
const password = 'SyntheticOnly123!';
const results = [], contexts = [], errors = [], voiceFrames = [];
const runDir = process.env.CARELOOP_E2E_RUN_DIR;
const artifacts = path.resolve('docs/testing/artifacts');
const browser = await chromium.launch({ channel: 'chrome', headless: true, args: [
  '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
  `--use-file-for-fake-audio-capture=${path.join(runDir, 'microphone.wav')}`,
  '--autoplay-policy=no-user-gesture-required', '--disable-background-networking',
] });
function redact(value) { return String(value).replace(/eyJ[\w-]+\.[\w-]+\.[\w-]+/g, '<redacted-token>'); }
async function step(id, scenario, action) {
  const started = Date.now();
  try {
    await action();
    results.push({ id, scenario, level: 4, status: 'PASS', milliseconds: Date.now() - started });
    console.log(`${id}=PASS`); return true;
  } catch (error) {
    results.push({ id, scenario, level: 4, status: 'FAIL', error: redact(error.message).slice(0, 1800), milliseconds: Date.now() - started });
    console.log(`${id}=FAIL`); return false;
  }
}
function blocked(id, scenario, reason) { results.push({ id, scenario, level: 4, status: 'BLOCKED', reason }); }
async function context() {
  const ctx = await browser.newContext({ viewport: { width: 430, height: 900 }, permissions: ['microphone'] });
  contexts.push(ctx);
  await ctx.route('**/*', route => {
    const url = new URL(route.request().url());
    return ['127.0.0.1', 'localhost'].includes(url.hostname) || ['blob:', 'data:'].includes(url.protocol) ? route.continue() : route.abort();
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(60000);
  page.on('pageerror', error => errors.push(redact(error.message).slice(0, 500)));
  page.on('websocket', ws => {
    if (!ws.url().includes('/api/v1/')) return;
    ws.on('framereceived', event => {
      if (typeof event.payload !== 'string') return;
      try {
        const data = JSON.parse(event.payload);
        voiceFrames.push({ route: new URL(ws.url()).pathname, type: data.type, code: data.code,
          attachments: data.attachments?.length ?? 0, ready: data.ready_for_review, opening: data.turn_id === 'opening' });
      } catch { /* binary audio */ }
    });
  });
  return page;
}
async function api(endpoint, options = {}) {
  const response = await fetch(backend + endpoint, options);
  assert.ok(response.ok, `Isolated API HTTP ${response.status} at ${endpoint.split('?')[0]}`);
  return response.json();
}
async function signIn(page, email) {
  const response = await page.goto(frontend + '/auth/login', { timeout: 120000 });
  assert.equal(response.status(), 200);
  await page.getByPlaceholder('name@example.com').fill(email);
  await page.getByPlaceholder('••••••••').fill(password);
  await page.getByText('دخول', { exact: true }).click();
}
async function patientHeaders() {
  const login = await api('/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ identifier: 'karim-browser@example.com', password }) });
  return { Authorization: `Bearer ${login.access_token}`, 'Content-Type': 'application/json' };
}
async function chat(page, question) {
  await page.getByLabel('سؤال مساعد CareLoop').fill(question);
  const pending = page.waitForResponse(r => r.url().endsWith('/doctor/assistant/answer') && r.request().method() === 'POST');
  await page.getByLabel('إرسال السؤال', { exact: true }).click();
  const response = await pending; assert.equal(response.status(), 200);
  return response.json();
}

let reception, patient, doctor, visit, saved, initialStory;
try {
  reception = await context();
  const receptionReady = await step('UI01', 'Reception login, patient and visit creation through actual forms', async () => {
    await signIn(reception, 'reception@example.com');
    await reception.getByText('مكتب الاستقبال', { exact: true }).waitFor();
    await reception.getByText('تسجيل زيارة جديدة', { exact: true }).click();
    await reception.getByPlaceholder('الاسم الكامل').fill('كريم Karim Test');
    await reception.getByPlaceholder('العمر', { exact: true }).fill('30');
    await reception.getByPlaceholder('الهاتف (اختياري)').fill('01000000201');
    await reception.getByPlaceholder('سبب الزيارة كما ذكره المريض').fill('ألم في البطن بعد الأكل');
    const created = reception.waitForResponse(r => r.url().endsWith('/workflow/visits') && r.request().method() === 'POST');
    await reception.getByText('تسجيل المريض في قائمة الانتظار', { exact: true }).click();
    const response = await created; assert.equal(response.status(), 201); visit = await response.json();
    await reception.getByText('تم تسجيل الزيارة', { exact: true }).waitFor();
  });
  const prescriptionReady = receptionReady && await step('UI02', 'Synthetic image upload, stored prescription and QR invitation display', async () => {
    await reception.getByText('إضافة روشتة لهذه الزيارة', { exact: true }).click();
    const file = reception.waitForEvent('filechooser');
    await reception.getByText('من الصور', { exact: true }).click();
    await (await file).setFiles(path.join(runDir, 'prescription.png'));
    await reception.getByText('متابعة', { exact: true }).click();
    await reception.getByText('تخطي', { exact: true }).click();
    await reception.getByText('متابعة', { exact: true }).click();
    const created = reception.waitForResponse(r => r.url().endsWith('/reception/prescriptions') && r.request().method() === 'POST');
    await reception.getByText('تأكيد وحفظ الروشتة', { exact: true }).click();
    const response = await created; assert.equal(response.status(), 201); saved = await response.json();
    assert.equal(saved.prescription.ocrStatus, 'not_started');
    await reception.getByText('كود تفعيل حساب المريض', { exact: true }).waitFor();
    assert.ok(await reception.locator('svg').count());
  });
  if (!receptionReady) blocked('UI02', 'Prescription upload', 'Visit creation failed');
  patient = await context();
  const patientReady = prescriptionReady && await step('UI03', 'QR activation and automatic initial-call entry', async () => {
    await patient.goto(`${frontend}/auth/activate?token=${encodeURIComponent(saved.activation.token)}`, { timeout: 90000 });
    await patient.getByPlaceholder('Email', { exact: true }).fill('karim-browser@example.com');
    await patient.getByPlaceholder('Password', { exact: true }).fill(password);
    await patient.getByPlaceholder('Confirm Password', { exact: true }).fill(password);
    await patient.getByText('Complete Registration', { exact: true }).click();
    await patient.getByText('عندك مكالمة أولى مع CareLoop', { exact: true }).waitFor();
    assert.equal(await patient.getByText('متابعتك القادمة', { exact: true }).count(), 0);
  });
  if (!prescriptionReady) blocked('UI03', 'Patient activation', 'Prescription/QR setup unavailable');
  let initialVoice = false, confirmed = false;
  if (patientReady) {
    initialVoice = await step('UI04', 'Patient initial hands-free call with Chromium fake microphone and real voice WebSocket', async () => {
      await patient.getByText('ابدأ المكالمة', { exact: true }).click();
      await patient.getByText('راجع اللي حكيته', { exact: true }).waitFor({ timeout: 75000 });
      assert.ok(voiceFrames.some(f => f.type === 'transcription_complete'));
    });
    if (!initialVoice) {
      // Independent review coverage after a failed UI voice path; never label the voice test PASS.
      await step('SETUP01', 'Explicit API setup for independent review tests after failed browser voice', async () => {
        const headers = await patientHeaders();
        let session = await api('/api/v1/patient/onboarding/session', { headers });
        const transcripts = JSON.parse(await readFile(path.join(runDir, 'transcripts.json'), 'utf8'));
        for (let i = 0; i < transcripts.initial.length && session.status !== 'ready_for_review'; i++) {
          await api('/api/v1/patient/onboarding/message', { method: 'POST', headers, body: JSON.stringify({ session_id: session.session_id, client_request_id: `browser-recovery-${i}`, message: transcripts.initial[i] }) });
          session = await api('/api/v1/patient/onboarding/session', { headers });
        }
        await patient.getByText('أكمّل بعدين', { exact: true }).click();
        await patient.getByText('راجع التقرير', { exact: true }).click();
        await patient.getByText('راجع اللي حكيته', { exact: true }).waitFor();
      });
    }
    confirmed = await step('UI05', 'Patient review and confirmation persist a report through the real API', async () => {
      await patient.getByText('تأكيد وحفظ المعلومات', { exact: true }).click();
      await patient.getByText('تم تأكيد معلوماتك', { exact: true }).waitFor();
      await patient.getByText('الدخول للصفحة الرئيسية', { exact: true }).click();
      const reports = await api('/api/v1/patient/reports', { headers: await patientHeaders() });
      assert.equal(reports.length, 1); assert.equal(reports[0].clinical_verification, 'unverified');
      assert.ok(reports[0].story.symptoms.values.some(value => value.includes('6/10')));
      assert.ok(reports[0].story.doctor_reported.tests_mentioned.includes('CBC'));
      initialStory = JSON.stringify(reports[0].story);
    });
  } else { blocked('UI04', 'Initial voice', 'Patient activation unavailable'); blocked('UI05', 'Review', 'Patient activation unavailable'); }

  doctor = await context();
  const doctorReady = await step('UI06', 'Doctor login and real text agent tool execution', async () => {
    await signIn(doctor, 'doctor@example.com');
    await doctor.getByText('CareLoop', { exact: true }).first().waitFor();
    await doctor.getByLabel('فتح مساعد CareLoop', { exact: true }).click();
    const reply = await chat(doctor, 'مين المرضى اللي عندي؟');
    assert.equal(reply.abstained, false);
    assert.ok(reply.patient_choices.some(p => p.id === visit?.patient_id || p.patient_id === visit?.patient_id));
  });
  let scheduled = false;
  if (doctorReady && confirmed) {
    await step('UI07', 'Patient choice and protected prescription action open a document modal', async () => {
      await doctor.getByText('كريم Karim Test', { exact: true }).last().click();
      await chat(doctor, 'افتح روشتة كريم');
      await doctor.getByLabel('إغلاق المستند', { exact: true }).waitFor();
      await doctor.getByLabel('إغلاق المستند', { exact: true }).click();
    });
    scheduled = await step('UI08', 'Doctor follow-up proposal requires explicit scheduling confirmation', async () => {
      const reply = await chat(doctor, 'اعملي متابعة بعد دقيقة');
      assert.ok(reply.proposed_followup);
      const saved = doctor.waitForResponse(r => r.url().endsWith('/doctor/assistant/followups') && r.request().method() === 'POST');
      await doctor.getByText('تأكيد الجدولة', { exact: true }).last().click();
      assert.equal((await saved).status(), 201);
    });
  } else { blocked('UI07', 'Document modal', 'Doctor/patient report unavailable'); blocked('UI08', 'Scheduling', 'Doctor/patient report unavailable'); }
  if (scheduled) {
    const followupEntry = await step('UI09', 'In-app notification, injected due clock and patient follow-up call entry', async () => {
      await patient.getByRole('tab', { name: /الإشعارات/ }).click();
      await patient.getByText('تم تحديد متابعة جديدة', { exact: true }).waitFor();
      await patient.getByRole('tab', { name: /الرئيسية/ }).click();
      await api('/__e2e__/advance', { method: 'POST', headers: { 'Content-Type': 'application/json', 'x-e2e-control': process.env.CARELOOP_E2E_RUN_TOKEN }, body: JSON.stringify({ minutes: 2 }) });
      await patient.getByRole('tab', { name: /متابعاتي/ }).click();
      await patient.getByRole('tab', { name: /الرئيسية/ }).click();
      await patient.getByText('ابدأ المتابعة', { exact: true }).waitFor({ timeout: 35000 });
      await patient.getByText('ابدأ المتابعة', { exact: true }).click();
      await patient.getByText('جلسة صوتية مع CareLoop', { exact: true }).waitFor();
    });
    if (followupEntry) await step('UI10', 'Follow-up voice, distinct review and confirmation', async () => {
      await patient.getByText('ابدأ الصوت', { exact: true }).click();
      await patient.getByText('راجع اللي قلته في المتابعة', { exact: true }).waitFor({ timeout: 75000 });
      await patient.getByText('تأكيد وحفظ المعلومات', { exact: true }).click();
      await patient.getByText('تم تأكيد معلوماتك', { exact: true }).waitFor();
      await patient.getByText('الدخول للصفحة الرئيسية', { exact: true }).click();
      await patient.getByRole('tab', { name: /متابعاتي/ }).click();
      const reports = await api('/api/v1/patient/reports', { headers: await patientHeaders() });
      assert.equal(reports.length, 2); assert.ok(reports.some(r => r.report_type === 'followup'));
      assert.equal(JSON.stringify(reports.find(r => r.report_type === 'initial').story), initialStory);
      assert.ok(reports.find(r => r.report_type === 'followup').story.symptoms.values.some(value => value.includes('3/10')));
    });
    else blocked('UI10', 'Follow-up voice', 'Follow-up entry unavailable');
  } else { blocked('UI09', 'Due follow-up', 'Scheduling unavailable'); blocked('UI10', 'Follow-up voice', 'Scheduling unavailable'); }
  if (doctorReady) {
    await step('UI11', 'Doctor voice: three agent turns, prescription modal and continuation', async () => {
      await doctor.getByLabel('إغلاق', { exact: true }).last().click();
      const count = () => voiceFrames.filter(f => f.route.includes('/doctor/') && f.type === 'assistant_audio_end' && !f.opening).length;
      const before = count();
      await doctor.getByRole('button', { name: 'ابدأ الصوت', exact: true }).click();
      await doctor.getByLabel('إغلاق المستند', { exact: true }).waitFor({ timeout: 45000 });
      assert.ok(voiceFrames.some(f => f.route.includes('/doctor/') && f.attachments > 0));
      await doctor.getByLabel('إغلاق المستند', { exact: true }).click();
      const deadline = Date.now() + 45000;
      while (Date.now() < deadline && count() < before + 3) {
        await new Promise(resolve => setTimeout(resolve, 250));
      }
      assert.ok(count() >= before + 3, 'Voice must continue after opening and closing a prescription');
      await doctor.getByRole('button', { name: 'إنهاء الصوت', exact: true }).click();
    });
  } else blocked('UI11', 'Doctor voice', 'Doctor login unavailable');
  await step('UI12', 'Temporary backend disconnect displays an error and login recovers', async () => {
    const failurePage = await context();
    await failurePage.route('**/api/v1/auth/login', route => route.abort('connectionrefused'));
    await signIn(failurePage, 'doctor@example.com');
    await failurePage.getByText(/تعذر الاتصال|تعذر الوصول|الاتصال بالخادم|Failed to fetch/).first().waitFor();
    await failurePage.unroute('**/api/v1/auth/login');
    await failurePage.getByText('دخول', { exact: true }).click();
    await failurePage.getByLabel('فتح مساعد CareLoop', { exact: true }).waitFor();
  });
  const snapshot = await api('/__e2e__/snapshot', { headers: { 'x-e2e-control': process.env.CARELOOP_E2E_RUN_TOKEN } });
  await writeFile(path.join(artifacts, 'browser-e2e.json'), JSON.stringify({ results, runtime_errors: errors, voice_events: voiceFrames, snapshot, initial_voice_succeeded: initialVoice }, null, 2));
  console.log(JSON.stringify({ browserTests: results.length, passed: results.filter(r => r.status === 'PASS').length, failed: results.filter(r => r.status === 'FAIL').length, blocked: results.filter(r => r.status === 'BLOCKED').length }));
  process.exitCode = results.some(r => r.status === 'FAIL' || r.status === 'BLOCKED') ? 1 : 0;
} finally { for (const ctx of contexts) await ctx.close(); await browser.close(); }
