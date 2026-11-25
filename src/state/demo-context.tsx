import { createContext, type PropsWithChildren, useContext, useEffect, useMemo, useState } from 'react';

import { apiClient, authTokenStore, type RemoteState } from '@/services/api-client';
import { resetOnboardingPrompt } from '@/services/onboarding-prompt-session';
import type { ClinicalSummary, DemoDocument, DemoState, Patient, UserRole } from '@/types';

const emptyState: DemoState = {
  activeRole: null, activeAccountId: null, activePatientId: '', currentUser: null, accounts: [],
  preferences: { autoGreetingVoice: true }, patients: [], appointments: [], visits: [], tasks: [], documents: [], notifications: [],
  prescriptions: [],
};
const emptyPatient: Patient = { id: '', name: '', age: 0, phone: '', email: '', avatarInitials: '', lastVisitDate: '', followUpStatus: 'on-track', invitationCode: '' };

interface DemoContextValue {
  state: DemoState;
  hydrated: boolean;
  activePatient: Patient;
  signIn: (identifier: string, password: string) => Promise<{ ok: boolean; role?: UserRole; message?: string }>;
  activatePatient: (input: { invitationCode: string; email: string; name: string; phone: string; password: string }) => Promise<{ ok: boolean; role?: UserRole; message?: string }>;
  activateWithQr: (input: { token: string; email: string; password: string }) => Promise<{ ok: boolean; role?: UserRole; message?: string }>;
  logout: () => Promise<void>;
  setAutoGreetingVoice: (enabled: boolean) => void;
  addPatient: (name: string, phone?: string) => Promise<Patient>;
  invitePatient: (patientId: string, intendedEmail?: string) => Promise<string>;
  createAppointment: (input: { patientId: string; startsAt: string; reason: string }) => Promise<void>;
  updateAppointment: (appointmentId: string, input: { startsAt: string; reason: string }) => Promise<void>;
  approveSummary: (patientId: string, summary: ClinicalSummary, recordingConsent?: boolean, existingVisitId?: string) => Promise<{ ok: boolean; message?: string }>;
  completeTask: (taskId: string) => Promise<void>;
  addDocument: (document: Pick<DemoDocument, 'patientId' | 'title' | 'uri'>) => Promise<void>;
  markNotificationRead: (id: string) => Promise<void>;
  refreshState: () => Promise<void>;
  resetDemo: () => Promise<void>;
}

const DemoContext = createContext<DemoContextValue | null>(null);

function toState(remote: RemoteState, preferences = emptyState.preferences): DemoState {
  return {
    ...emptyState,
    activeRole: remote.active_role,
    activeAccountId: remote.active_account_id,
    activePatientId: remote.active_patient_id ?? '',
    currentUser: { id: remote.user.id, email: remote.user.email, displayName: remote.user.display_name, role: remote.user.role, isActive: remote.user.is_active },
    preferences,
    patients: remote.patients,
    appointments: remote.appointments,
    visits: remote.visits,
    tasks: remote.tasks,
    documents: remote.documents,
    prescriptions: remote.prescriptions,
    notifications: remote.notifications,
  };
}

function messageFor(error: unknown) {
  return error instanceof Error && error.message ? error.message : 'تعذر تنفيذ العملية. تحقق من اتصال الخادم وحاول مرة أخرى.';
}

export function DemoProvider({ children }: PropsWithChildren) {
  const [state, setState] = useState<DemoState>(emptyState);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    let mounted = true;
    void (async () => {
      try {
        const token = await authTokenStore.get();
        if (token) {
          const remote = await apiClient.state(token);
          if (mounted) setState(toState(remote));
        }
      } catch {
        await authTokenStore.clear();
      } finally {
        if (mounted) setHydrated(true);
      }
    })();
    return () => { mounted = false; };
  }, []);

  const value = useMemo<DemoContextValue>(() => {
    const refresh = async (token: string, preferences = state.preferences) => {
      try {
        const remote = await apiClient.state(token);
        setState(toState(remote, preferences));
      } catch (error) {
        if (error && typeof error === 'object' && 'status' in error && (error as { status?: number }).status === 401) {
          await authTokenStore.clear();
          setState(emptyState);
        }
        throw error;
      }
    };
    const signIn = async (identifier: string, password: string) => {
      try {
        const result = await apiClient.login(identifier, password);
        if (result.user.role === 'patient') resetOnboardingPrompt(result.user.id);
        await authTokenStore.set(result.access_token);
        await refresh(result.access_token);
        return { ok: true, role: result.user.role };
      } catch (error) { return { ok: false, message: messageFor(error) }; }
    };
    const activatePatient = async (input: { invitationCode: string; email: string; name: string; phone: string; password: string }) => {
      try {
        const result = await apiClient.activatePatient(input);
        resetOnboardingPrompt(result.user.id);
        await authTokenStore.set(result.access_token);
        await refresh(result.access_token);
        return { ok: true, role: result.user.role };
      } catch (error) { return { ok: false, message: messageFor(error) }; }
    };
    const activateWithQr = async (input: { token: string; email: string; password: string }) => {
      try {
        const result = await apiClient.activatePatientQr(input);
        resetOnboardingPrompt(result.user.id);
        await authTokenStore.set(result.access_token);
        await refresh(result.access_token);
        return { ok: true, role: result.user.role };
      } catch (error) { return { ok: false, message: messageFor(error) }; }
    };
    const logout = async () => { await authTokenStore.clear(); setState(emptyState); };
    const setAutoGreetingVoice = (enabled: boolean) => setState((current) => ({ ...current, preferences: { ...current.preferences, autoGreetingVoice: enabled } }));
    const addPatient = async (name: string, phone?: string) => {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      const created = await apiClient.createPatient(token, { name, phone });
      await refresh(token);
      const refreshed = await apiClient.state(token);
      return refreshed.patients.find((item) => item.id === created.id) ?? {
        ...emptyPatient,
        id: created.id,
        name: created.full_name,
        phone: created.phone ?? '',
        avatarInitials: created.full_name.split(/\s+/).slice(0, 2).map((part) => part[0]).join(''),
        accountStatus: 'not_activated',
      };
    };
    const invitePatient = async (patientId: string, intendedEmail?: string) => {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      return (await apiClient.createInvitation(token, patientId, intendedEmail)).invitation_code;
    };
    const createAppointment = async (input: { patientId: string; startsAt: string; reason: string }) => {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      await apiClient.createAppointment(token, input);
      await refresh(token);
    };
    const updateAppointment = async (appointmentId: string, input: { startsAt: string; reason: string }) => {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      await apiClient.updateAppointment(token, appointmentId, input);
      await refresh(token);
    };
    const approveSummary = async (patientId: string, summary: ClinicalSummary, recordingConsent?: boolean, existingVisitId?: string) => {
      try {
        const token = await authTokenStore.get();
        if (!token) throw new Error('انتهت جلسة الدخول.');
        const visit = existingVisitId ? { id: existingVisitId } : await apiClient.createVisit(token, patientId, recordingConsent);
        await apiClient.saveDraft(token, visit.id, summary);
        await apiClient.approveVisit(token, visit.id);
        await refresh(token);
        return { ok: true };
      } catch (error) { return { ok: false, message: messageFor(error) }; }
    };
    const completeTask = async (taskId: string) => {
      const token = await authTokenStore.get();
      if (!token) return;
      await apiClient.completeTask(token, taskId);
      await refresh(token);
    };
    const addDocument = async (document: Pick<DemoDocument, 'patientId' | 'title' | 'uri'>) => {
      const token = await authTokenStore.get();
      if (!token) throw new Error('انتهت جلسة الدخول.');
      await apiClient.uploadDocument(token, document.title, document.uri);
      await refresh(token);
    };
    const markNotificationRead = async (id: string) => {
      const token = await authTokenStore.get();
      if (!token) return;
      await apiClient.markNotificationRead(token, id);
      await refresh(token);
    };
    const refreshState = async () => {
      const token = await authTokenStore.get();
      if (token) await refresh(token);
    };
    return { state, hydrated, activePatient: state.patients.find((patient) => patient.id === state.activePatientId) ?? state.patients[0] ?? emptyPatient, signIn, activatePatient, activateWithQr, logout, setAutoGreetingVoice, addPatient, invitePatient, createAppointment, updateAppointment, approveSummary, completeTask, addDocument, markNotificationRead, refreshState, resetDemo: logout };
  }, [hydrated, state]);
  return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
}

export function useDemo() {
  const context = useContext(DemoContext);
  if (!context) throw new Error('useDemo must be used within DemoProvider');
  return context;
}
