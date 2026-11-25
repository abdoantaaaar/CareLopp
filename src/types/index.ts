export type UserRole = 'doctor' | 'receptionist' | 'patient';
export type TaskStatus = 'pending' | 'completed' | 'submitted' | 'reviewed';
export type FollowUpStatus = 'on-track' | 'attention' | 'complete';
export type AssistantStatus = 'idle' | 'listening' | 'processing' | 'speaking' | 'success' | 'error';

export interface Patient {
  id: string;
  name: string;
  age: number;
  phone: string;
  email: string;
  avatarInitials: string;
  lastVisitDate: string;
  followUpStatus: FollowUpStatus;
  invitationCode: string;
  accountStatus?: 'not_activated' | 'active';
}

export interface Appointment {
  id: string;
  patientId: string;
  date: string;
  time: string;
  type: string;
  status: 'upcoming' | 'waiting' | 'completed';
}

export interface Medication {
  id: string;
  name: string;
  strength?: string | null;
  dose?: string | null;
  doseUnit?: string | null;
  quantity?: string | null;
  timing?: string | null;
  duration?: string | null;
  instructions: string;
  startDate?: string | null;
  endDate?: string | null;
  status?: string;
  approvedAt?: string | null;
}

export interface DemoAccount {
  id: string;
  role: UserRole;
  identifiers: string[];
  password: string;
  patientId?: string;
  active: boolean;
}

export interface DemoPreferences {
  autoGreetingVoice: boolean;
}

export interface CurrentUser {
  id: string;
  email: string;
  displayName: string;
  role: UserRole;
  isActive: boolean;
}

export interface ClinicalSummary {
  symptoms: string;
  previousMedications: string;
  doctorInstructions: string;
  prescribedMedications: Medication[];
  tasks: string[];
  followUpDate: string;
  followUpInterval?: string;
  followUpInstructions?: string;
  followUpStatus?: string;
  followUpIsAppointment?: boolean;
  doctorNotes: string;
}

export interface MedicalSummaryMedication {
  name: string;
  strength: string | null;
  dose: string | null;
  dose_unit: string | null;
  quantity: string | null;
  frequency: string | null;
  duration: string | null;
  administration_instructions: string | null;
  start_date: string | null;
  end_date: string | null;
  time_taken: string | null;
  source_text: string | null;
  provenance: 'patient_reported' | 'doctor_prescribed' | null;
  confirmed_by_doctor: boolean;
}

export interface MedicalSummaryUncertainty {
  category: 'transcription' | 'duration' | 'medication' | 'follow_up' | 'consistency' | 'other';
  message: string;
  source_text: string;
}

export interface MedicalTaskCandidate {
  title: string;
  description: string | null;
  category: 'laboratory_test' | 'medical_investigation' | 'follow_up_action' | 'general_instruction';
  due_date: string | null;
  source_text: string | null;
  confirmed_by_doctor: boolean;
}

export interface FollowUpPlanCandidate {
  interval_text: string | null;
  instructions: string | null;
  follow_up_date: string | null;
  confirmed_by_doctor: boolean;
}

export interface MedicalSummaryPayload {
  symptoms_positive: string[];
  symptoms_negative: string[];
  symptoms_duration: string | null;
  medical_history: string[];
  patient_medications: MedicalSummaryMedication[];
  doctor_prescribed_medications: MedicalSummaryMedication[];
  requested_tests: string[];
  doctor_instructions: string[];
  follow_up: string | null;
  uncertain_information: string[];
  uncertainty_details: MedicalSummaryUncertainty[];
  medical_tasks: MedicalTaskCandidate[];
  follow_up_plan: FollowUpPlanCandidate | null;
  summary_ar: string;
}

export interface Visit {
  id: string;
  patientId: string;
  date: string;
  title: string;
  summary: ClinicalSummary;
  approved: boolean;
  hasAiSummary?: boolean;
  isDemo: boolean;
}

export interface CareTask {
  id: string;
  patientId: string;
  visitId: string;
  title: string;
  detail: string;
  category: string;
  dueLabel: string;
  status: TaskStatus;
  completedAt: string | null;
}

export interface DemoDocument {
  id: string;
  patientId: string;
  title: string;
  uri: string;
  createdAt: string;
  status: 'submitted' | 'reviewed';
}

export interface Prescription {
  id: string;
  patientId: string;
  visitId?: string | null;
  doctorId: string | null;
  doctorName?: string | null;
  createdAt: string;
  ocrStatus: 'not_started' | string;
  hasFront: boolean;
  hasBack: boolean;
}

export interface AppNotification {
  id: string;
  role: UserRole;
  title: string;
  body: string;
  createdAt: string;
  read: boolean;
  kind: 'document' | 'task' | 'appointment' | 'plan' | 'follow_up';
}

export interface DemoState {
  activeRole: UserRole | null;
  activeAccountId: string | null;
  activePatientId: string;
  currentUser: CurrentUser | null;
  accounts: DemoAccount[];
  preferences: DemoPreferences;
  patients: Patient[];
  appointments: Appointment[];
  visits: Visit[];
  tasks: CareTask[];
  documents: DemoDocument[];
  prescriptions: Prescription[];
  notifications: AppNotification[];
}

