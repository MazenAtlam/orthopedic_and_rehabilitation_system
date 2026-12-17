import { apiClient } from './client';
import type {
  AccessLogPage,
  Allergy,
  BundleImportResult,
  CatalogueItem,
  ClinicalNote,
  ClinicalOrder,
  ConsentScope,
  ConsentState,
  Diagnosis,
  DuplicatePair,
  Encounter,
  InsuranceCoverage,
  Observation,
  PatientSummary,
  Problem,
  Reminder,
  RisDashboard,
  SnomedConcept,
  TerminologyRelease,
} from '../types/clinical';
import type { VolumeMeta } from '../features/imaging/lab/imageMath';
import type {
  ModelEvaluation,
  SimulationInputs,
  SimulationResult,
  StorageReport,
  WaitingItem,
  BoneSegmentation,
  AttemptInput,
  CoachLimits,
  CoachState,
} from '../types/operations';
import type {
  DevMailMessage,
  DicomQcReport,
  Hl7MessageDetail,
  Hl7MessageSummary,
  Hl7Parsed,
  Hl7Stats,
  Appointment,
  CdssResult,
  FhirBundle,
  FinancialReport,
  Icd10Code,
  Invoice,
  MedicalRecord,
  RecordHistory,
  Patient,
  PatientReport,
  PaymentRecord,
  ProfileResponse,
  ProfileUpdatePayload,
  Prescription,
  RehabSession,
  Scan,
  ScanAnnotation,
  KeyImage,
  ServiceItem,
  Staff,
  SystemReport,
  TreatmentPlan,
  User,
} from '../types';

export interface RegisterPayload {
  full_name: string;
  email: string;
  password: string;
  birth_date: string;
  gender: 'male' | 'female';
  phone?: string | null;
  address?: string | null;
}

export const authApi = {
  register: (payload: RegisterPayload) =>
    apiClient.post<{
      user_id: number;
      patient_id: number;
      email: string;
      role: string;
      user: User;
      verification_required: boolean;
    }>('/auth/register', payload),
  login: (email: string, password: string) =>
    apiClient.post<{ access_token: string; token_type: string; expires_in: number; user: User }>(
      '/auth/login',
      { email, password },
    ),
  logout: () => apiClient.post<{ message: string }>('/auth/logout'),
  forgotPassword: (email: string) =>
    apiClient.post<{ message: string }>('/auth/forgot-password', { email }),
  resetPassword: (payload: { token: string; new_password: string; confirm_password: string }) =>
    apiClient.post<{ message: string }>('/auth/reset-password', payload),
  verifyEmail: (token: string) =>
    apiClient.post<{ message: string; email: string }>('/auth/verify-email', { token }),
  resendVerification: (email: string) =>
    apiClient.post<{ message: string }>('/auth/resend-verification', { email }),
  devMailbox: () => apiClient.get<{ messages: DevMailMessage[] }>('/auth/dev-mailbox'),
};

export const profileApi = {
  get: () => apiClient.get<ProfileResponse>('/profile'),
  update: (payload: ProfileUpdatePayload) => apiClient.put<ProfileResponse>('/profile', payload),
};

export const usersApi = {
  listUsers: (params?: { role?: string; is_active?: boolean; q?: string }) =>
    apiClient.get<User[]>('/users', { params }),
  createUser: (data: {
    email: string;
    password: string;
    role: 'admin' | 'staff';
    full_name?: string;
    staff_type?: string;
    specialty?: string;
  }) => apiClient.post<User>('/users', data),
  updateUser: (
    id: number,
    data: {
      role?: 'admin' | 'staff' | 'patient';
      is_active?: boolean;
      full_name?: string;
      staff_type?: string;
      specialty?: string;
    },
  ) => apiClient.patch<User>(`/users/${id}`, data),
  listPatients: (q?: string) =>
    apiClient.get<Patient[]>('/patients', { params: q ? { q } : undefined }),
  getPatient: (id: number) => apiClient.get<Patient>(`/patients/${id}`),
  updatePatient: (id: number, data: Partial<Patient>) =>
    apiClient.put<Patient>(`/patients/${id}`, data),
  listStaff: (params?: { staff_type?: string; q?: string }) =>
    apiClient.get<Staff[]>('/staff', { params }),
};

export const appointmentsApi = {
  list: (params?: { patient?: number; staff?: number; date?: string; status?: string }) =>
    apiClient.get<Appointment[]>('/appointments', { params }),
  book: (data: {
    patient_id: number;
    staff_id: number;
    type: Appointment['type'];
    start_time: string;
    end_time: string;
    notes?: string;
  }) => apiClient.post<Appointment>('/appointments', data),
  update: (
    id: number,
    data: {
      start_time?: string;
      end_time?: string;
      status?: Appointment['status'];
      type?: Appointment['type'];
      notes?: string;
    },
  ) => apiClient.patch<Appointment>(`/appointments/${id}`, data),
  cancel: (id: number) => apiClient.delete<Appointment>(`/appointments/${id}`),
  getAvailability: (staffId: number, date: string) =>
    apiClient.get<string[]>(`/staff/${staffId}/availability`, { params: { date } }),
};

export const clinicalApi = {
  getPatientRecords: (patientId: number) =>
    apiClient.get<MedicalRecord[]>(`/patients/${patientId}/records`),
  createRecord: (data: {
    patient_id: number;
    appointment_id?: number | null;
    visit_date?: string;
    chief_complaint?: string | null;
    affected_area?: string | null;
    diagnosis?: string | null;
    icd10_code?: string | null;
    notes?: string | null;
  }) => apiClient.post<MedicalRecord>('/records', data),
  updateRecord: (id: number, data: Partial<MedicalRecord>) =>
    apiClient.put<MedicalRecord>(`/records/${id}`, data),
  getRecord: (id: number) => apiClient.get<MedicalRecord>(`/records/${id}`),
  recordVersions: (id: number) => apiClient.get<RecordHistory>(`/records/${id}/versions`),
  restoreRecordVersion: (id: number, version: number, currentVersion: number) =>
    apiClient.post<MedicalRecord>(`/records/${id}/versions/${version}/restore`, {
      version: currentVersion,
    }),
  addPrescription: (
    recordId: number,
    data: {
      medication: string;
      dose?: string | null;
      frequency?: string | null;
      duration?: string | null;
      instructions?: string | null;
    },
  ) => apiClient.post<Prescription>(`/records/${recordId}/prescriptions`, data),
  prescriptionPdf: (id: number) =>
    apiClient.get<Blob>(`/prescriptions/${id}/pdf`, { responseType: 'blob' }),
  getPatientPrescriptions: (patientId: number) =>
    apiClient.get<Prescription[]>(`/patients/${patientId}/prescriptions`),
};

export const rehabApi = {
  listPlans: (params?: { patient_id?: number; status?: string }) =>
    apiClient.get<TreatmentPlan[]>('/treatment-plans', { params }),
  createPlan: (data: {
    patient_id: number;
    record_id?: number | null;
    title: string;
    goal?: string | null;
    start_date: string;
    end_date?: string | null;
  }) => apiClient.post<TreatmentPlan>('/treatment-plans', data),
  updatePlan: (
    id: number,
    data: {
      title?: string;
      goal?: string | null;
      end_date?: string | null;
      status?: TreatmentPlan['status'];
    },
  ) => apiClient.patch<TreatmentPlan>(`/treatment-plans/${id}`, data),
  logSession: (
    planId: number,
    data: {
      appointment_id?: number | null;
      session_date?: string;
      exercises?: string | null;
      pain_score?: number | null;
      range_of_motion?: number | null;
      notes?: string | null;
    },
  ) => apiClient.post<RehabSession>(`/treatment-plans/${planId}/sessions`, data),
  listSessions: (planId: number) =>
    apiClient.get<RehabSession[]>(`/treatment-plans/${planId}/sessions`),
};

export const billingApi = {
  listServices: (includeInactive = false) =>
    apiClient.get<ServiceItem[]>('/services', {
      params: includeInactive ? { include_inactive: 'true' } : undefined,
    }),
  saveService: (data: {
    service_id?: number;
    name: string;
    description?: string | null;
    price: string | number;
    is_active?: boolean;
  }) => apiClient.post<ServiceItem>('/services', data),
  createInvoice: (data: {
    patient_id: number;
    appointment_id?: number;
    icd10_code?: string;
    issue_date?: string;
    due_date: string;
    items: { service_id: number; quantity: number }[];
  }) => apiClient.post<Invoice>('/invoices', data),
  listInvoices: (params?: { patient_id?: number; status?: string }) =>
    apiClient.get<Invoice[]>('/invoices', { params }),
  getInvoice: (id: number) => apiClient.get<Invoice>(`/invoices/${id}`),
  payInvoice: (
    id: number,
    data: { amount: string | number; method: 'cash' | 'card' | 'online'; simulate?: string },
    idempotencyKey?: string,
  ) =>
    apiClient.post<{ payment: PaymentRecord; invoice: Invoice }>(
      `/invoices/${id}/payments`,
      data,
      idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : undefined,
    ),
  searchIcd10: (q = '') => apiClient.get<Icd10Code[]>('/icd10', { params: q ? { q } : undefined }),
};

export const reportsApi = {
  getSystem: (params?: { start?: string; end?: string }) =>
    apiClient.get<SystemReport>('/reports/system', { params }),
  getPatients: (params?: { start?: string; end?: string }) =>
    apiClient.get<PatientReport>('/reports/patients', { params }),
  getFinancial: (params?: { start?: string; end?: string }) =>
    apiClient.get<FinancialReport>('/reports/financial', { params }),
};

export const imagingApi = {
  uploadScan: (formData: FormData) =>
    apiClient.post<Scan & { instances_uploaded?: number }>('/scans', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  listScans: (patientId: number) =>
    apiClient.get<Scan[]>('/scans', { params: { patient_id: patientId } }),
  getViewerToken: (scanId: number) =>
    apiClient.get<{ viewer_token: string; ohif_url: string; expires_in?: number }>(
      `/scans/${scanId}/viewer-token`,
    ),
  analyzeScan: (scanId: number) => apiClient.post<CdssResult>(`/scans/${scanId}/analyze`),
  getCdssResult: (scanId: number) => apiClient.get<CdssResult>(`/scans/${scanId}/cdss-result`),
  explainCdssResult: (resultId: number) =>
    apiClient.post<{ explained: boolean; grid: number; max_drop: number }>(
      `/cdss-results/${resultId}/explanation`,
    ),
  explanationBlob: (resultId: number) =>
    apiClient.get<Blob>(`/cdss-results/${resultId}/explanation.png`, { responseType: 'blob' }),
  removeScan: (scanId: number) => apiClient.delete<void>(`/scans/${scanId}`),
  reviewCdssResult: (resultId: number, review_status: 'accepted' | 'rejected') =>
    apiClient.patch<CdssResult>(`/cdss-results/${resultId}/review`, { review_status }),
  /** Orthanc preview (overlay=0) or the CDSS overlay PNG (overlay=1), same visibility as the result. */
  fetchCdssImageBlob: (resultId: number, overlay: 0 | 1 = 0) =>
    apiClient.get<Blob>(`/cdss-results/${resultId}/image`, {
      params: { overlay },
      responseType: 'blob',
    }),
  listAnnotations: (scanId: number) =>
    apiClient.get<ScanAnnotation[]>(`/scans/${scanId}/annotations`),
  saveAnnotation: (
    scanId: number,
    data: Omit<ScanAnnotation, 'annotation_id' | 'scan_id' | 'created_by' | 'created_at'>,
  ) => apiClient.post<ScanAnnotation>(`/scans/${scanId}/annotations`, data),
  updateAnnotation: (annotationId: number, note: string | null) =>
    apiClient.patch<ScanAnnotation>(`/annotations/${annotationId}`, { note }),
  deleteAnnotation: (annotationId: number) =>
    apiClient.delete<void>(`/annotations/${annotationId}`),
  // Bonus B2: annotated images saved into the patient record.
  listKeyImages: (scanId: number) => apiClient.get<KeyImage[]>(`/scans/${scanId}/key-images`),
  saveKeyImage: (scanId: number, data: { image: string; title?: string; note?: string | null }) =>
    apiClient.post<KeyImage>(`/scans/${scanId}/key-images`, data),
  keyImageBlob: (keyImageId: number) =>
    apiClient.get<Blob>(`/key-images/${keyImageId}/image`, { responseType: 'blob' }),
  deleteKeyImage: (keyImageId: number) => apiClient.delete<void>(`/key-images/${keyImageId}`),
  // Image lab (MPR, filters, measurements, 3D) and DICOM quality control.
  getSeries: (scanId: number) => apiClient.get<VolumeMeta>(`/scans/${scanId}/series`),
  getVolume: (scanId: number) =>
    apiClient.get<ArrayBuffer>(`/scans/${scanId}/volume.bin`, { responseType: 'arraybuffer' }),
  getQc: (scanId: number) => apiClient.get<DicomQcReport>(`/scans/${scanId}/qc`),
  segmentation: (scanId: number) =>
    apiClient.get<BoneSegmentation>(`/scans/${scanId}/segmentation`),
  boneStl: (scanId: number) =>
    apiClient.get<Blob>(`/scans/${scanId}/bone.stl`, { responseType: 'blob' }),
};

export const fhirApi = {
  getMetadata: () => apiClient.get<Record<string, unknown>>('/fhir/metadata'),
  searchResource: <T = Record<string, unknown>>(
    resourceType: string,
    params?: Record<string, string>,
  ) => apiClient.get<FhirBundle<T>>(`/fhir/${resourceType}`, { params }),
  readResource: <T = Record<string, unknown>>(resourceType: string, id: string | number) =>
    apiClient.get<T>(`/fhir/${resourceType}/${id}`),
  createResource: <T = Record<string, unknown>>(
    resourceType: string,
    body: Record<string, unknown>,
  ) => apiClient.post<T>(`/fhir/${resourceType}`, body),
};

// HL7 v2.5 Message Inspector and Retry & Replay Center.
export const hl7Api = {
  list: (
    params: { direction?: string; status?: string; type?: string; patient_id?: number } = {},
  ) => apiClient.get<Hl7MessageSummary[]>('/hl7/messages', { params }),
  get: (id: number) => apiClient.get<Hl7MessageDetail>(`/hl7/messages/${id}`),
  stats: () => apiClient.get<Hl7Stats>('/hl7/stats'),
  retry: (id: number) => apiClient.post<Hl7MessageSummary>(`/hl7/messages/${id}/retry`),
  replay: (id: number) => apiClient.post<Hl7MessageSummary>(`/hl7/messages/${id}/replay`),
  dispatch: () => apiClient.post<{ attempted: number }>('/hl7/dispatch'),
  inspect: (raw: string) => apiClient.post<Hl7Parsed>('/hl7/inspect', { raw }),
  receive: (raw: string) =>
    apiClient.post<{ reply: string; parsed: Hl7Parsed }>('/hl7/inbound', { raw }),
};

// Phase 6: clinical record, encounters (ADT), orders/RIS, results and coding.
type Body = Record<string, unknown>;
export const recordApi = {
  summary: (patientId: number) => apiClient.get<PatientSummary>(`/patients/${patientId}/summary`),
  allergies: (patientId: number) => apiClient.get<Allergy[]>(`/patients/${patientId}/allergies`),
  addAllergy: (patientId: number, body: Body) =>
    apiClient.post<Allergy>(`/patients/${patientId}/allergies`, body),
  setAllergyStatus: (id: number, status: 'active' | 'inactive') =>
    apiClient.patch<Allergy>(`/allergies/${id}`, { status }),
  problems: (patientId: number) => apiClient.get<Problem[]>(`/patients/${patientId}/problems`),
  addProblem: (patientId: number, body: Body) =>
    apiClient.post<Problem>(`/patients/${patientId}/problems`, body),
  setProblemStatus: (id: number, status: Problem['status']) =>
    apiClient.patch<Problem>(`/problems/${id}`, { status }),
  notes: (patientId: number) => apiClient.get<ClinicalNote[]>(`/patients/${patientId}/notes`),
  addNote: (patientId: number, body: Body) =>
    apiClient.post<ClinicalNote>(`/patients/${patientId}/notes`, body),
  consents: (patientId: number) => apiClient.get<ConsentState>(`/patients/${patientId}/consents`),
  setConsent: (patientId: number, scope: ConsentScope, granted: boolean) =>
    apiClient.post<ConsentState['current']>(`/patients/${patientId}/consents`, { scope, granted }),
  encounters: (patientId: number) =>
    apiClient.get<Encounter[]>(`/patients/${patientId}/encounters`),
  startEncounter: (patientId: number, body: Body) =>
    apiClient.post<Encounter>(`/patients/${patientId}/encounters`, body),
  transfer: (id: number, location: string) =>
    apiClient.post<Encounter>(`/encounters/${id}/transfer`, { location }),
  closeEncounter: (id: number, disposition: string) =>
    apiClient.post<Encounter & { pending_coding: number }>(`/encounters/${id}/close`, {
      disposition,
    }),
  observations: (patientId: number, code?: string) =>
    apiClient.get<Observation[]>(`/patients/${patientId}/observations`, {
      params: code ? { code } : {},
    }),
  addMeasure: (patientId: number, code: string, value: number) =>
    apiClient.post<Observation>(`/patients/${patientId}/observations`, { code, value }),
  catalogue: () => apiClient.get<CatalogueItem[]>('/orders/catalogue'),
  orders: (params: Record<string, string | number> = {}) =>
    apiClient.get<ClinicalOrder[]>('/orders', { params }),
  order: (id: number) => apiClient.get<ClinicalOrder>(`/orders/${id}`),
  placeOrder: (patientId: number, body: Body) =>
    apiClient.post<ClinicalOrder>(`/patients/${patientId}/orders`, body),
  setOrderStatus: (id: number, body: Body) =>
    apiClient.post<ClinicalOrder>(`/orders/${id}/status`, body),
  addResult: (id: number, body: Body) => apiClient.post<Observation>(`/orders/${id}/results`, body),
  saveReport: (id: number, body: Body) =>
    apiClient.put<ClinicalOrder>(`/orders/${id}/report`, body),
  risDashboard: () => apiClient.get<RisDashboard>('/ris/dashboard'),
  radiologists: () =>
    apiClient.get<{ staff_id: number; full_name: string }[]>('/staff/radiologists'),
  duplicates: () => apiClient.get<DuplicatePair[]>('/patients/duplicates'),
  exportCsv: () => apiClient.get<Blob>('/research/export.csv', { responseType: 'blob' }),
  searchConcepts: (q: string) =>
    apiClient.get<{
      release: { name: string; version: string; fictional: boolean };
      items: SnomedConcept[];
    }>('/terminology/search', { params: { q } }),
  diagnoses: (patientId: number) => apiClient.get<Diagnosis[]>(`/patients/${patientId}/diagnoses`),
  addDiagnosis: (patientId: number, body: Body) =>
    apiClient.post<Diagnosis>(`/patients/${patientId}/diagnoses`, body),
  pendingDiagnoses: () => apiClient.get<Diagnosis[]>('/diagnoses/pending'),
  setCodes: (id: number, selections: { group: number; code: string }[], confirm: boolean) =>
    apiClient.put<Diagnosis>(`/diagnoses/${id}/codes`, { selections, confirm }),
  releases: () => apiClient.get<TerminologyRelease[]>('/terminology/releases'),
  importRelease: (body: unknown) =>
    apiClient.post<TerminologyRelease>('/terminology/releases', body),
  activateRelease: (id: number) =>
    apiClient.post<TerminologyRelease>(`/terminology/releases/${id}/activate`),
  reminders: (patientId: number) => apiClient.get<Reminder[]>(`/patients/${patientId}/reminders`),
  coverages: (patientId: number) =>
    apiClient.get<InsuranceCoverage[]>(`/patients/${patientId}/coverages`),
  addCoverage: (patientId: number, body: Body) =>
    apiClient.post<InsuranceCoverage>(`/patients/${patientId}/coverages`, body),
  setCoverageActive: (id: number, active: boolean) =>
    apiClient.patch<InsuranceCoverage>(`/coverages/${id}`, { active }),
  importBundle: (patientId: number, bundle: unknown) =>
    apiClient.post<BundleImportResult>(`/patients/${patientId}/import/fhir-bundle`, bundle),
  accessLog: (params: Record<string, string | number>) =>
    apiClient.get<AccessLogPage>('/audit', { params }),
};

export const operationsApi = {
  inventory: () =>
    apiClient.get<
      {
        item_id: number;
        sku: string;
        name: string;
        quantity: number;
        reorder_at: number;
        low_stock: boolean;
      }[]
    >('/operations/inventory'),
  createStock: (data: { sku: string; name: string; reorder_at: number }) =>
    apiClient.post('/operations/inventory', data),
  adjustStock: (id: number, data: { change: number; reason: string }) =>
    apiClient.post(`/operations/inventory/${id}/movements`, data),
  stockHistory: (id: number) =>
    apiClient.get<
      { movement_id: number; change: number; balance: number; reason: string; created_at: string }[]
    >(`/operations/inventory/${id}/movements`),
  waitingList: () => apiClient.get<WaitingItem[]>('/scheduling/waiting-list'),
  simulate: (body: SimulationInputs) =>
    apiClient.post<SimulationResult>('/scheduling/simulate', body),
  modelEvaluation: () => apiClient.get<ModelEvaluation>('/ai/model-evaluation'),
  storageConsistency: () => apiClient.get<StorageReport>('/admin/storage-consistency'),
};

export const coachApi = {
  coach: (planId: number) => apiClient.get<CoachState>(`/treatment-plans/${planId}/coach`),
  recordAttempt: (planId: number, body: AttemptInput) =>
    apiClient.post(`/treatment-plans/${planId}/exercise-attempts`, body),
  setLimits: (planId: number, body: CoachLimits) =>
    apiClient.put<CoachLimits>(`/treatment-plans/${planId}/exercise-limits`, body),
};
