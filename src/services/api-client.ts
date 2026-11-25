import type { ClinicalSummary, DemoState, MedicalSummaryPayload, Prescription, UserRole } from '@/types';
import { tokenStorage } from '@/services/token-storage';
import { boundedAssistantHistory } from '@/services/assistant-service';
import { audioRecordingExtension } from '@/services/audio-file-type';
import { Platform } from 'react-native';

const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');
export const apiBaseUrl = API_URL;

export interface ApiUser {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface ApiPatientRecord {
  id: string;
  full_name: string;
  phone: string | null;
  date_of_birth: string | null;
  portal_user_id: string | null;
}

export interface RemoteState {
  active_role: UserRole;
  active_account_id: string;
  active_patient_id: string | null;
  user: ApiUser;
  patients: DemoState['patients'];
  appointments: DemoState['appointments'];
  visits: DemoState['visits'];
  tasks: DemoState['tasks'];
  documents: DemoState['documents'];
  prescriptions: DemoState['prescriptions'];
  notifications: DemoState['notifications'];
}

export interface ReceptionPatient {
  id: string;
  full_name: string;
  phone: string | null;
  age: number | null;
  file_id: string;
  account_status: 'active' | 'not_activated';
  prescription_count: number;
}

export interface WorkflowDoctor { id: string; name: string; specialty: string | null }
export interface WorkflowFollowUp {
  id: string; visit_id: string; patient_id: string; patient_name: string;
  doctor_id: string; doctor_name: string; scheduled_for: string;
  status: 'scheduled' | 'cancelled' | 'completed'; note: string | null;
  checked_in_visit_id: string | null;
}
export interface WorkflowVisit {
  id: string; clinic_id: string; patient_id: string; patient_name: string;
  patient_age: number | null; doctor_id: string; doctor_name: string;
  specialty: string | null; chief_complaint: string | null;
  complaint_source: string; visit_date: string;
  intake_status: 'waiting' | 'checked_in' | 'in_progress' | 'completed' | 'cancelled';
  follow_up: WorkflowFollowUp | null; prescriptions: Prescription[];
}

export interface ActivationQr {
  token: string;
  activation_url: string;
  expires_at: string;
}

export interface ActivationPreview {
  patient_name: string;
  age: number | null;
  expires_at: string;
}

export interface TranscriptionResult {
  visit_id: string;
  status: 'completed';
  transcript: string;
  language: string;
  model: string;
  processing_time_seconds: number;
  summary_status: string;
  summary: MedicalSummaryPayload | null;
  summary_error: string | null;
  summary_updated_at: string | null;
}

export interface MedicalSummaryResponse {
  visit_id: string;
  status: string;
  transcript: string | null;
  summary: MedicalSummaryPayload | null;
  model: string | null;
  error_message: string | null;
  generated_at: string | null;
  updated_at: string | null;
  approved_at: string | null;
}

export interface RagSearchResult {
  visit_id: string;
  report_id: string | null;
  content: string;
  similarity: number;
  source: 'approved_medical_visit' | 'confirmed_patient_report' | 'visit_metadata';
  clinical_verification: 'approved' | 'unverified';
  source_version: number;
  visit_date: string | null;
}

export interface RagSearchResponse {
  question: string;
  results: RagSearchResult[];
  retrieval_only: true;
  notice: string;
}

export interface RagAnswerResponse {
  question: string;
  answer: string;
  source_visit_ids: string[];
  sources: RagSearchResult[];
  abstained: boolean;
  generated_by_model: boolean;
  model: string | null;
  notice: string;
  patient_id?: string | null;
  patient_choices?: { patient_id: string; name: string; phone: string | null }[];
  attachments?: { document_id: string; patient_id: string; filename: string; mime_type: string; uploaded_at: string; prescription_id?: string | null; side?: string | null; notice: string }[];
  ui_actions?: { type: 'open_document'; document_id: string; presentation: 'modal' }[];
  proposed_followup?: {
    patient_id: string;
    patient_name: string;
    source_report_id: string;
    due_at: string;
    delay_minutes: number;
  } | null;
}

export interface DoctorFollowUpScheduleResponse {
  opportunity_id: string;
  patient_name: string;
  due_at: string;
  delay_minutes: number;
  message: string;
}

export interface RagVoiceAnswerResponse {
  transcript: string;
  answer: RagAnswerResponse;
  audio_base64: string;
  audio_media_type: string;
}

export type OnboardingStatus = 'not_started' | 'in_progress' | 'ready_for_review' | 'completed';
export type OnboardingStage = 'opening' | 'storytelling' | 'clarification' | 'paused' | 'review' | 'completed';
export interface OnboardingTurn {
  id: string;
  client_request_id: string;
  patient_message: string;
  assistant_message: string;
  selected_topic: string | null;
  created_at: string;
}
export interface OnboardingSession {
  session_id: string;
  visit_context: {
    visit_id: string;
    patient_first_name: string;
    specialty: string | null;
    chief_complaint: string | null;
    visit_date: string;
  };
  status: OnboardingStatus;
  stage: OnboardingStage;
  opening_message: string;
  draft_story: Record<string, unknown>;
  asked_topics: string[];
  corrections: Record<string, unknown>[];
  uncertainty: Record<string, unknown>;
  turns: OnboardingTurn[];
  created_at: string;
  updated_at: string;
  resumed: boolean;
  conversation_type: 'initial' | 'followup';
  follow_up_opportunity_id: string | null;
}
export interface OnboardingStatusResponse {
  has_session: boolean;
  session_id: string | null;
  visit_id: string | null;
  status: OnboardingStatus | null;
  stage: OnboardingStage | null;
  ready_for_review: boolean;
}
export interface OnboardingMessageResponse {
  session_id: string;
  client_request_id: string;
  status: OnboardingStatus;
  stage: OnboardingStage;
  assistant_message: string;
  selected_topic: string | null;
  ready_for_review: boolean;
  clarification_required: boolean;
  safety_flags: { code: string; matched_category: string; notice: string }[];
}
export interface OnboardingConfirmationResponse {
  session_id: string;
  report_id: string;
  visit_id: string;
  status: 'completed';
  completion_message: string;
  confirmed_at: string;
  already_completed: boolean;
  source: 'patient_reported';
  clinical_verification: 'unverified';
}
export interface VoiceSessionTicket {
  ticket: string;
  expires_at: string;
  websocket_path: string;
}

export interface PatientFollowUpOpportunity {
  id: string;
  visit_id: string;
  source_report_id: string;
  interval_days: number;
  due_at: string;
  effective_due_at: string;
  status: 'scheduled' | 'available' | 'in_progress' | 'completed' | 'skipped' | 'postponed';
  available: boolean;
  active_session_id: string | null;
  completed_report_id: string | null;
}

export interface PatientTimelineEvent {
  event_id: string;
  visit_id: string;
  event_type: 'initial_report' | 'followup_report';
  occurred_at: string;
  title: string;
  summary: string[];
  source: 'patient_reported';
  clinical_verification: 'unverified';
}

export interface DemoClock {
  enabled: boolean;
  simulated: boolean;
  mode: 'real' | 'days' | 'minutes';
  offset_days: number;
  test_minutes: number | null;
  countdown_seconds: number | null;
  next_follow_up_id: string | null;
  next_follow_up_at: string | null;
  real_now: string;
  effective_now: string;
}

export interface ApiError extends Error {
  status: number;
}

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has('Accept')) headers.set('Accept', 'application/json');
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  const raw = await response.text();
  let body: unknown = null;
  try {
    body = raw ? JSON.parse(raw) : null;
  } catch {
    body = raw;
  }
  if (!response.ok) {
    if (response.status === 401) await tokenStorage.clear();
    const rawDetail = typeof body === 'object' && body && 'detail' in body ? (body as { detail: unknown }).detail : null;
    const isAssistantRequest = path.includes('/assistant/');
    const isActivationRequest = path.includes('/activation/') || path.includes('/activate-qr');
    const isOnboardingMessage = path.endsWith('/patient/onboarding/message');
    const assistantBusyMessage = typeof rawDetail === 'string' && rawDetail.toLowerCase().includes('embedding')
      ? 'خدمة البحث في السجل وصلت للحد المؤقت للمزوّد. انتظر لحظات ثم حاول مرة أخرى.'
      : 'نموذج الإجابة مشغول مؤقتًا. انتظر لحظات ثم حاول مرة أخرى.';
    const detail = isActivationRequest && response.status === 400
      ? 'كود التفعيل غير صالح أو انتهت صلاحيته أو تم استخدامه. اطلب كودًا جديدًا من الاستقبال.'
      : isActivationRequest && response.status === 409
        ? 'الحساب مفعّل بالفعل أو البريد الإلكتروني مستخدم. جرّب تسجيل الدخول.'
      : isActivationRequest && response.status === 429
        ? 'محاولات كثيرة في وقت قصير. انتظر دقيقة وحاول مرة أخرى.'
      : isAssistantRequest && response.status === 401
      ? 'انتهت جلسة الدخول. سجل الدخول مرة أخرى.'
      : isAssistantRequest && response.status === 403
      ? 'البحث الدلالي مقصور حاليًا على بيئة التطوير والبيانات الصناعية لحماية خصوصية المرضى.'
      : isAssistantRequest && response.status === 429
        ? assistantBusyMessage
      : isAssistantRequest && response.status === 503
        ? 'المساعد المبني على السجل غير مفعّل أو غير مكتمل الإعداد على الخادم حاليًا.'
        : isAssistantRequest && (response.status === 502 || response.status === 504)
          ? 'تعذر إنشاء إجابة موثقة من السجل الآن. حاول مرة أخرى لاحقًا.'
          : isOnboardingMessage && response.status === 429
            ? 'خدمة تنظيم القصة مشغولة مؤقتًا. استنى لحظات وحاول تاني؛ كلامك ما اتحذفش.'
          : isOnboardingMessage && response.status >= 502
            ? 'تعذر تنظيم المعلومات مؤقتًا. كلامك ما اتحذفش وتقدر تحاول تاني.'
          : response.status === 401
      ? 'البريد الإلكتروني أو رقم الهاتف أو كلمة المرور غير صحيحة.'
      : response.status === 422
        ? path.includes('/summary') ? 'راجع حقول الملخص، خاصة أسماء الأدوية والملخص العربي، ثم حاول الحفظ.' : 'البيانات المدخلة غير مكتملة أو غير صالحة.'
        : response.status === 409 && path.includes('/summary')
          ? 'تغيرت المسودة على الخادم. احتفظ بتعديلاتك الحالية وراجع النسخة الأحدث قبل المحاولة مجددًا.'
        : response.status === 413
          ? 'حجم التسجيل أكبر من الحد المسموح.'
          : response.status === 415
            ? 'صيغة التسجيل غير مدعومة أو لا تطابق محتواه.'
            : response.status === 429
              ? 'الخدمة مشغولة مؤقتًا. حاول مرة أخرى.'
              : response.status === 503 || response.status === 504
                ? 'خدمة التفريغ غير متاحة حاليًا. تحقق من إعداد الخادم.'
                : typeof rawDetail === 'string' ? rawDetail : 'تعذر الاتصال بالخادم.';
    const error = new Error(detail) as ApiError;
    error.status = response.status;
    throw error;
  }
  return body as T;
}

export const authTokenStore = {
  get: () => tokenStorage.get(),
  set: (token: string) => tokenStorage.set(token),
  clear: () => tokenStorage.clear(),
};

export const apiClient = {
  async login(identifier: string, password: string) {
    return request<{ access_token: string; user: ApiUser }>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ identifier, email: identifier.includes('@') ? identifier.trim().toLowerCase() : undefined, password }),
    });
  },
  async activatePatient(input: { invitationCode: string; email: string; name: string; phone: string; password: string }) {
    return request<{ access_token: string; user: ApiUser }>('/api/v1/auth/activate-patient', {
      method: 'POST',
      body: JSON.stringify({ invitation_code: input.invitationCode, email: input.email, display_name: input.name, phone: input.phone, password: input.password }),
    });
  },
  validateActivation: (token: string) => request<ActivationPreview>('/api/v1/auth/activation/validate', { method: 'POST', body: JSON.stringify({ token }) }),
  activatePatientQr: (input: { token: string; email: string; password: string }) => request<{ access_token: string; user: ApiUser }>('/api/v1/auth/activate-qr', {
    method: 'POST',
    body: JSON.stringify(input),
  }),
  forgotPassword: (email: string) => request<{ message: string; delivery_configured: boolean }>('/api/v1/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email }) }),
  state: (token: string) => request<RemoteState>('/api/v1/sync/state', {}, token),
  patientProfile: (token: string) => request<{ id: string; name: string; age: number | null; email: string; phone: string | null }>('/api/v1/patient/profile', {}, token),
  onboardingStatus: (token: string) => request<OnboardingStatusResponse>('/api/v1/patient/onboarding/status', {}, token),
  startOnboarding: (token: string, visitId?: string) => request<OnboardingSession>('/api/v1/patient/onboarding/start', {
    method: 'POST',
    body: JSON.stringify({ visit_id: visitId ?? null }),
  }, token),
  onboardingSession: (token: string, sessionId?: string) => request<OnboardingSession>(`/api/v1/patient/onboarding/session${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`, {}, token),
  sendOnboardingMessage: (token: string, input: { sessionId: string; message: string; clientRequestId: string }) => request<OnboardingMessageResponse>('/api/v1/patient/onboarding/message', {
    method: 'POST',
    body: JSON.stringify({ session_id: input.sessionId, message: input.message, client_request_id: input.clientRequestId }),
  }, token),
  issueOnboardingVoiceTicket: (token: string, sessionId: string) => request<VoiceSessionTicket>('/api/v1/patient/onboarding/voice-ticket', {
    method: 'POST',
    body: JSON.stringify({ session_id: sessionId }),
  }, token),
  confirmOnboarding: (token: string, input: { sessionId: string; finalStory: Record<string, unknown>; expectedUpdatedAt: string }) => request<OnboardingConfirmationResponse>('/api/v1/patient/onboarding/confirm', {
    method: 'POST',
    body: JSON.stringify({
      session_id: input.sessionId,
      final_story: input.finalStory,
      expected_updated_at: input.expectedUpdatedAt,
    }),
  }, token),
  patientFollowUps: (token: string) => request<PatientFollowUpOpportunity[]>('/api/v1/patient/followups', {}, token),
  startPatientFollowUp: (token: string, id: string) => request<{ opportunity: PatientFollowUpOpportunity; session: OnboardingSession }>(`/api/v1/patient/followups/${id}/start`, { method: 'POST' }, token),
  skipPatientFollowUp: (token: string, id: string) => request<PatientFollowUpOpportunity>(`/api/v1/patient/followups/${id}/skip`, { method: 'POST' }, token),
  postponePatientFollowUp: (token: string, id: string, days = 1) => request<PatientFollowUpOpportunity>(`/api/v1/patient/followups/${id}/postpone`, { method: 'POST', body: JSON.stringify({ days }) }, token),
  patientTimeline: (token: string) => request<PatientTimelineEvent[]>('/api/v1/patient/timeline', {}, token),
  doctorPatientTimeline: (token: string, patientId: string) => request<PatientTimelineEvent[]>(`/api/v1/doctor/patients/${patientId}/timeline`, {}, token),
  getDemoClock: (token: string) => request<DemoClock>('/api/v1/patient/demo-clock', {}, token),
  advanceDemoClock: (token: string, days: number) => request<DemoClock>('/api/v1/patient/demo-clock', { method: 'POST', body: JSON.stringify({ advance_days: days }) }, token),
  scheduleDemoFollowUp: (token: string, minutes: 1 | 2 | 3) => request<DemoClock>('/api/v1/patient/demo-clock', { method: 'POST', body: JSON.stringify({ after_minutes: minutes }) }, token),
  skipDemoFollowUpWaiting: (token: string) => request<DemoClock>('/api/v1/patient/demo-clock', { method: 'POST', body: JSON.stringify({ skip_waiting: true }) }, token),
  resetDemoClock: (token: string) => request<DemoClock>('/api/v1/patient/demo-clock', { method: 'POST', body: JSON.stringify({ reset: true }) }, token),
  async transcribeOnboarding(token: string, sessionId: string, uri: string) {
    const form = new FormData();
    form.append('session_id', sessionId);
    form.append('consent_confirmed', 'true');
    let filename = 'patient-story.m4a';
    let contentType = 'audio/mp4';
    if (Platform.OS === 'web') {
      const audioResponse = await fetch(uri);
      if (!audioResponse.ok) throw new Error('تعذر قراءة التسجيل من المتصفح. يمكنك كتابة إجابتك بدلًا من ذلك.');
      const blob = await audioResponse.blob();
      contentType = blob.type || 'audio/webm';
      const extension = audioRecordingExtension(contentType);
      filename = `patient-story.${extension}`;
      form.append('file', new File([blob], filename, { type: contentType }));
    } else {
      const extension = uri.split('.').pop()?.split('?')[0]?.toLowerCase();
      const safeExtension = extension && ['mp3', 'wav', 'm4a', 'webm', 'ogg', 'flac'].includes(extension) ? extension : 'm4a';
      filename = `patient-story.${safeExtension}`;
      contentType = safeExtension === 'm4a' ? 'audio/mp4' : `audio/${safeExtension === 'mp3' ? 'mpeg' : safeExtension}`;
      form.append('file', { uri, name: filename, type: contentType } as unknown as Blob);
    }
    return request<{ transcript: string; language: 'ar'; model: string }>('/api/v1/patient/onboarding/transcribe', { method: 'POST', body: form }, token);
  },
  receptionHome: (token: string) => request<{ recent_prescriptions: { id: string; patient_id: string; patient_name: string; created_at: string }[] }>('/api/v1/reception/home', {}, token),
  receptionDoctors: (token: string) => request<{ id: string; name: string }[]>('/api/v1/reception/doctors', {}, token),
  workflowDoctors: (token: string) => request<WorkflowDoctor[]>('/api/v1/workflow/doctors', {}, token),
  workflowVisits: (token: string, patientId?: string, intakeStatus?: string) => {
    const params = new URLSearchParams();
    if (patientId) params.set('patient_id', patientId);
    if (intakeStatus) params.set('intake_status', intakeStatus);
    return request<WorkflowVisit[]>(`/api/v1/workflow/visits${params.size ? `?${params.toString()}` : ''}`, {}, token);
  },
  createWorkflowVisit: (token: string, input: {
    patientId?: string; patientFullName?: string; patientPhone?: string; patientAge?: number;
    doctorId: string; specialty?: string; chiefComplaint: string; visitDate?: string;
  }) => request<WorkflowVisit>('/api/v1/workflow/visits', { method: 'POST', body: JSON.stringify({
    patient_id: input.patientId, patient_full_name: input.patientFullName,
    patient_phone: input.patientPhone, patient_age: input.patientAge,
    doctor_id: input.doctorId, specialty: input.specialty,
    chief_complaint: input.chiefComplaint, visit_date: input.visitDate,
    intake_status: 'waiting',
  }) }, token),
  workflowFollowUps: (token: string, bucket: 'all' | 'upcoming' | 'due' | 'overdue' = 'all') => request<WorkflowFollowUp[]>(`/api/v1/workflow/follow-ups?bucket=${bucket}`, {}, token),
  scheduleFollowUp: (token: string, visitId: string, input: { afterDays?: number; scheduledFor?: string; note?: string }) => request<WorkflowFollowUp>(`/api/v1/workflow/visits/${visitId}/follow-up`, { method: 'PUT', body: JSON.stringify({ after_days: input.afterDays, scheduled_for: input.scheduledFor, note: input.note }) }, token),
  updateFollowUp: (token: string, id: string, input: { scheduledFor?: string; status?: 'scheduled' | 'cancelled' | 'completed'; note?: string }) => request<WorkflowFollowUp>(`/api/v1/workflow/follow-ups/${id}`, { method: 'PATCH', body: JSON.stringify({ scheduled_for: input.scheduledFor, status: input.status, note: input.note }) }, token),
  checkInFollowUp: (token: string, id: string, chiefComplaint?: string) => request<WorkflowVisit>(`/api/v1/workflow/follow-ups/${id}/check-in`, { method: 'POST', body: JSON.stringify({ chief_complaint: chiefComplaint }) }, token),
  receptionPatients: (token: string, query = '') => request<ReceptionPatient[]>(`/api/v1/reception/patients?q=${encodeURIComponent(query)}`, {}, token),
  receptionPatient: (token: string, patientId: string) => request<ReceptionPatient & { prescriptions: Prescription[] }>(`/api/v1/reception/patients/${patientId}`, {}, token),
  updateReceptionPatient: (token: string, patientId: string, input: { fullName?: string; phone?: string | null; age?: number | null }) => request<ReceptionPatient>(`/api/v1/reception/patients/${patientId}`, { method: 'PATCH', body: JSON.stringify({ full_name: input.fullName, phone: input.phone, age: input.age }) }, token),
  reissueActivation: (token: string, patientId: string) => request<ActivationQr>(`/api/v1/reception/patients/${patientId}/activation`, { method: 'POST' }, token),
  async savePrescription(token: string, input: {
    frontUri: string;
    backUri?: string;
    patientId?: string;
    patientName?: string;
    patientPhone?: string;
    patientAge?: number;
    doctorId?: string;
    visitId?: string;
  }) {
    const form = new FormData();
    await appendImage(form, 'front_image', input.frontUri, 'prescription-front');
    if (input.backUri) await appendImage(form, 'back_image', input.backUri, 'prescription-back');
    if (input.patientId) form.append('patient_id', input.patientId);
    if (input.patientName) form.append('patient_name', input.patientName);
    if (input.patientPhone) form.append('patient_phone', input.patientPhone);
    if (input.patientAge !== undefined) form.append('patient_age', String(input.patientAge));
    if (input.doctorId) form.append('doctor_id', input.doctorId);
    if (input.visitId) form.append('visit_id', input.visitId);
    form.append('front_crop_metadata', JSON.stringify({ source: 'device_document_scanner_or_picker' }));
    if (input.backUri) form.append('back_crop_metadata', JSON.stringify({ source: 'device_document_scanner_or_picker' }));
    return request<{ prescription: Prescription; patient: ReceptionPatient; activation: ActivationQr | null }>('/api/v1/reception/prescriptions', { method: 'POST', body: form }, token);
  },
  createPatient: (token: string, input: { name: string; phone?: string; dateOfBirth?: string }) => request<ApiPatientRecord>('/api/v1/doctor/patients', {
    method: 'POST',
    body: JSON.stringify({ full_name: input.name, phone: input.phone || null, date_of_birth: input.dateOfBirth || null }),
  }, token),
  createInvitation: (token: string, patientId: string, intendedEmail?: string) => request<{ invitation_code: string }>('/api/v1/doctor/patient-invitations', { method: 'POST', body: JSON.stringify({ patient_id: patientId, intended_email: intendedEmail || null }) }, token),
  createAppointment: (token: string, input: { patientId: string; startsAt: string; reason?: string }) => request<{ id: string }>('/api/v1/doctor/appointments', {
    method: 'POST',
    body: JSON.stringify({ patient_id: input.patientId, starts_at: input.startsAt, reason: input.reason || null }),
  }, token),
  updateAppointment: (token: string, appointmentId: string, input: { startsAt?: string; reason?: string }) => request<{ ok: boolean }>(`/api/v1/doctor/appointments/${appointmentId}`, {
    method: 'PATCH',
    body: JSON.stringify({ starts_at: input.startsAt, reason: input.reason }),
  }, token),
  createVisit: (token: string, patientId: string, recordingConsent?: boolean) => request<{ id: string }>(`/api/v1/doctor/patients/${patientId}/visits`, { method: 'POST', body: JSON.stringify({ recording_consent: recordingConsent }) }, token),
  async transcribeVisit(token: string, visitId: string, uri: string) {
    const form = new FormData();
    let filename = 'recording.m4a';
    let contentType = 'audio/mp4';

    if (Platform.OS === 'web') {
      const response = await fetch(uri);
      if (!response.ok) throw new Error('تعذر قراءة التسجيل من المتصفح.');
      const blob = await response.blob();
      contentType = blob.type || 'audio/webm';
      const extension = audioRecordingExtension(contentType);
      filename = `recording.${extension}`;
      form.append('file', new File([blob], filename, { type: contentType }));
    } else {
      const extension = uri.split('.').pop()?.split('?')[0]?.toLowerCase();
      const supportedExtension = extension && ['mp3', 'wav', 'm4a', 'webm', 'ogg', 'flac'].includes(extension) ? extension : 'm4a';
      filename = `recording.${supportedExtension}`;
      contentType = supportedExtension === 'm4a' ? 'audio/mp4' : `audio/${supportedExtension === 'mp3' ? 'mpeg' : supportedExtension}`;
      form.append('file', { uri, name: filename, type: contentType } as unknown as Blob);
    }

    return request<TranscriptionResult>(`/api/v1/doctor/visits/${visitId}/transcribe`, { method: 'POST', body: form }, token);
  },
  getMedicalSummary: (token: string, visitId: string) => request<MedicalSummaryResponse>(`/api/v1/doctor/visits/${visitId}/summary`, {}, token),
  updateMedicalSummary: (token: string, visitId: string, summary: MedicalSummaryPayload, expectedUpdatedAt: string) => request<MedicalSummaryResponse>(`/api/v1/doctor/visits/${visitId}/summary`, {
    method: 'PUT',
    body: JSON.stringify({ summary, expected_updated_at: expectedUpdatedAt }),
  }, token),
  retryMedicalSummary: (token: string, visitId: string) => request<MedicalSummaryResponse>(`/api/v1/doctor/visits/${visitId}/summary/retry`, { method: 'POST' }, token),
  searchPatientHistory: (token: string, question: string, topK = 3) => request<RagSearchResponse>('/api/v1/patient/assistant/search', {
    method: 'POST',
    body: JSON.stringify({ question, top_k: topK }),
  }, token),
  answerPatientQuestion: (token: string, question: string, history: { role: 'user' | 'assistant'; content: string }[] = []) => request<RagAnswerResponse>('/api/v1/patient/assistant/answer', {
    method: 'POST',
    body: JSON.stringify({ question, history: boundedAssistantHistory(history) }),
  }, token),
  answerDoctorPatientQuestion: (token: string, patientId: string, question: string, history: { role: 'user' | 'assistant'; content: string }[] = []) => request<RagAnswerResponse>(`/api/v1/doctor/patients/${patientId}/assistant/answer`, {
    method: 'POST',
    body: JSON.stringify({ question, history: boundedAssistantHistory(history) }),
  }, token),
  answerDoctorQuestion: (token: string, question: string, patientId?: string | null, history: { role: 'user' | 'assistant'; content: string }[] = []) => request<RagAnswerResponse>('/api/v1/doctor/assistant/answer', {
    method: 'POST',
    body: JSON.stringify({ question, patient_id: patientId || null, history: boundedAssistantHistory(history) }),
  }, token),
  confirmDoctorFollowUp: (token: string, sourceReportId: string, delayMinutes: number) => request<DoctorFollowUpScheduleResponse>('/api/v1/doctor/assistant/followups', {
    method: 'POST',
    body: JSON.stringify({ source_report_id: sourceReportId, delay_minutes: delayMinutes }),
  }, token),
  doctorDocumentUrl: (documentId: string) => `${API_URL}/api/v1/doctor/documents/${encodeURIComponent(documentId)}/download`,
  doctorPrescriptionImageUrl: (prescriptionId: string, side: string) => `${API_URL}/api/v1/prescriptions/${encodeURIComponent(prescriptionId)}/images/${encodeURIComponent(side)}`,
  issueDoctorAssistantVoiceTicket: (token: string, patientId?: string | null) => request<VoiceSessionTicket>(`/api/v1/doctor/assistant/voice-ticket${patientId ? `?patient_id=${encodeURIComponent(patientId)}` : ''}`, { method: 'POST' }, token),
  voicePatientQuestion: (token: string, uri: string) => uploadAssistantVoice(token, '/api/v1/patient/assistant/voice', uri),
  voiceDoctorPatientQuestion: (token: string, patientId: string, uri: string) => uploadAssistantVoice(token, `/api/v1/doctor/patients/${patientId}/assistant/voice`, uri),
  saveDraft: (token: string, visitId: string, summary: ClinicalSummary) => request('/api/v1/doctor/visits/' + visitId + '/draft', {
    method: 'PUT',
    body: JSON.stringify({
      symptoms: summary.symptoms,
      previous_medications: summary.previousMedications,
      physician_notes: summary.doctorNotes,
      follow_up_instructions: summary.doctorInstructions,
      follow_up_date: summary.followUpDate || null,
      medications: summary.prescribedMedications.map((item) => ({
        medication_name: item.name,
        strength_text: item.strength ?? null,
        dosage_text: item.dose ?? '',
        dose_unit: item.doseUnit ?? null,
        quantity_text: item.quantity ?? null,
        frequency_text: item.timing ?? '',
        duration_text: item.duration ?? '',
        administration_instructions: item.instructions || null,
        additional_instructions: item.instructions,
      })),
      tasks: summary.tasks ?? [],
    }),
  }, token),
  approveVisit: (token: string, visitId: string, expectedUpdatedAt?: string, acknowledgeUncertainty = false) => request(`/api/v1/doctor/visits/${visitId}/approve`, {
    method: 'POST',
    body: expectedUpdatedAt ? JSON.stringify({ expected_updated_at: expectedUpdatedAt, acknowledge_uncertainty: acknowledgeUncertainty }) : undefined,
  }, token),
  completeTask: (token: string, taskId: string) => request(`/api/v1/patient/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify({ status: 'completed' }) }, token),
  markNotificationRead: (token: string, id: string) => request(`/api/v1/notifications/${id}/read`, { method: 'PATCH' }, token),
  async uploadDocument(token: string, title: string, uri: string) {
    const form = new FormData();
    form.append('title', title);
    form.append('file', { uri, name: `${title || 'document'}.jpg`, type: 'image/jpeg' } as unknown as Blob);
    return request('/api/v1/patient/documents', { method: 'POST', body: form }, token);
  },
};

async function uploadAssistantVoice(token: string, path: string, uri: string) {
  const form = new FormData();
  form.append('consent_confirmed', 'true');
  if (Platform.OS === 'web') {
    const response = await fetch(uri);
    if (!response.ok) throw new Error('تعذر قراءة التسجيل الصوتي.');
    const blob = await response.blob();
    const mime = blob.type || 'audio/webm';
    const extension = audioRecordingExtension(mime);
    form.append('file', new File([blob], `assistant-question.${extension}`, { type: mime }));
  } else {
    const extension = uri.split('.').pop()?.split('?')[0]?.toLowerCase();
    const safe = extension && ['mp3', 'wav', 'm4a', 'webm', 'ogg', 'flac'].includes(extension) ? extension : 'm4a';
    form.append('file', { uri, name: `assistant-question.${safe}`, type: safe === 'm4a' ? 'audio/mp4' : `audio/${safe === 'mp3' ? 'mpeg' : safe}` } as unknown as Blob);
  }
  return request<RagVoiceAnswerResponse>(path, { method: 'POST', body: form }, token);
}

async function appendImage(form: FormData, field: string, uri: string, baseName: string) {
  if (Platform.OS === 'web') {
    const response = await fetch(uri);
    if (!response.ok) throw new Error('تعذر قراءة صورة الروشتة من المتصفح.');
    const blob = await response.blob();
    const mime = blob.type === 'image/png' ? 'image/png' : 'image/jpeg';
    const extension = mime === 'image/png' ? 'png' : 'jpg';
    form.append(field, new File([blob], `${baseName}.${extension}`, { type: mime }));
    return;
  }
  const clean = uri.split('?')[0].toLowerCase();
  const isPng = clean.endsWith('.png');
  form.append(field, { uri, name: `${baseName}.${isPng ? 'png' : 'jpg'}`, type: isPng ? 'image/png' : 'image/jpeg' } as unknown as Blob);
}

export async function prescriptionImageSource(prescriptionId: string, side: 'front' | 'back') {
  const token = await authTokenStore.get();
  return {
    uri: `${API_URL}/api/v1/prescriptions/${prescriptionId}/images/${side}`,
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  };
}

export function onboardingSpeechUrl(sessionId: string, clientRequestId?: string) {
  const params = new URLSearchParams({ session_id: sessionId });
  if (clientRequestId) params.set('client_request_id', clientRequestId);
  return `${API_URL}/api/v1/patient/onboarding/speech?${params.toString()}`;
}
