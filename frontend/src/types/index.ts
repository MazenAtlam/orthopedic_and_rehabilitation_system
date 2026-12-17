export type UserRole = 'admin' | 'staff' | 'patient';
export type StaffType = 'doctor' | 'physiotherapist' | 'radiologist' | 'nurse';

export interface User {
  user_id: number;
  email: string;
  role: UserRole;
  is_active: boolean;
  email_verified?: boolean;
  full_name: string | null;
  staff_type?: StaffType | null;
  specialty?: string | null;
  patient_id?: number | null;
  staff_id?: number | null;
  created_at?: string;
}

export interface Patient {
  patient_id: number;
  user_id: number;
  email?: string;
  full_name: string;
  birth_date: string;
  gender: 'male' | 'female';
  phone: string | null;
  address: string | null;
  national_id?: string | null;
  emergency_contact: string | null;
}

export interface Staff {
  staff_id: number;
  user_id: number;
  email?: string;
  full_name: string;
  staff_type: StaffType;
  specialty: string | null;
  license_no: string | null;
  phone: string | null;
}

export interface ProfileResponse {
  user: User;
  patient: Patient | null;
  staff: Staff | null;
}

export type ProfileUpdatePayload = Partial<
  Pick<
    Patient,
    | 'full_name'
    | 'birth_date'
    | 'gender'
    | 'phone'
    | 'address'
    | 'national_id'
    | 'emergency_contact'
  >
> & {
  specialty?: string | null;
  email?: string;
  current_password?: string;
};

export interface Appointment {
  appointment_id: number;
  patient_id: number;
  patient_name?: string | null;
  staff_id: number;
  staff_name?: string | null;
  type: 'consultation' | 'therapy' | 'imaging';
  start_time: string;
  end_time: string;
  status: 'booked' | 'completed' | 'cancelled' | 'no_show';
  notes?: string | null;
}

export interface Icd10Code {
  code: string;
  description: string;
  category: string;
}

export interface MedicalRecord {
  record_id: number;
  patient_id: number;
  patient_name?: string | null;
  staff_id: number;
  staff_name?: string | null;
  appointment_id?: number | null;
  visit_date: string;
  chief_complaint: string | null;
  affected_area: string | null;
  diagnosis: string | null;
  icd10_code: string | null;
  icd10_description?: string | null;
  notes?: string | null;
  /** B3.3: the version an edit must be based on. */
  version?: number;
}

export interface RecordHistory {
  current_version: number;
  versions: {
    version: number;
    change_kind: 'update' | 'restore';
    changed_by: number;
    changed_at: string;
    changes: { field: string; before: string | null; after: string | null }[];
  }[];
}

export interface Prescription {
  prescription_id: number;
  record_id: number;
  patient_id?: number;
  medication: string;
  dose: string | null;
  frequency: string | null;
  duration: string | null;
  instructions: string | null;
  created_at?: string;
}

export interface TreatmentPlan {
  plan_id: number;
  patient_id: number;
  patient_name?: string | null;
  staff_id: number;
  staff_name?: string | null;
  record_id?: number | null;
  title: string;
  goal: string | null;
  start_date: string;
  end_date: string | null;
  status: 'active' | 'completed' | 'stopped';
}

export interface RehabSession {
  session_id: number;
  plan_id: number;
  appointment_id?: number | null;
  session_date: string;
  exercises: string | null;
  pain_score: number | null;
  range_of_motion: number | null;
  notes?: string | null;
}

export interface Scan {
  scan_id: number;
  patient_id: number;
  record_id?: number | null;
  study_uid: string;
  orthanc_id?: string;
  modality: string | null;
  body_part: string | null;
  study_date: string | null;
  uploaded_by: number;
  uploaded_at: string;
}

/**
 * One AI box. x, y = top-left corner; w, h = size. All are fractions (0..1) of
 * the original image width and height, with x + w <= 1 and y + h <= 1.
 */
export interface Detection {
  label: 'fracture';
  confidence: number;
  x: number;
  y: number;
  w: number;
  h: number;
}

/** GET /scans/:id/cdss-result (see docs/cdss-contract/CDSS_Screen_Contract_F24.md). */
export interface CdssResult {
  result_id: number;
  scan_id: number;
  model_version: string;
  /** "Possible fracture (N regions)" or "No fracture detected" (D10). */
  finding: string | null;
  /** Highest box confidence, or null when there are no boxes (D3). */
  confidence: number | null;
  /** Sorted by confidence, highest first. */
  detections: Detection[];
  image_width: number | null;
  image_height: number | null;
  report_text: string | null;
  review_status: 'pending' | 'accepted' | 'rejected';
  reviewed_by?: number | null;
  created_at: string;
  /** Authenticated overlay PNG (C4). */
  overlay_url: string;
}

export interface ScanAnnotation {
  annotation_id: number;
  scan_id: number;
  created_by: number;
  /** bbox = an AI box copied in when a clinician accepted a CDSS result. */
  type:
    'arrow' | 'length' | 'angle' | 'note' | 'bbox' | 'area' | 'rectangle' | 'ellipse' | 'freehand';
  data: Record<string, unknown>;
  note: string | null;
  created_at: string;
}

/** Bonus B2: an annotated viewer image saved into the patient record. */
export interface KeyImage {
  key_image_id: number;
  scan_id: number;
  record_id: number | null;
  created_by: number;
  title: string;
  note: string | null;
  created_at: string;
  size_bytes: number;
  image_url: string;
}

export interface ServiceItem {
  service_id: number;
  name: string;
  description?: string | null;
  price: number | string;
  is_active: boolean;
}

export interface InvoiceItem {
  item_id: number;
  invoice_id?: number;
  service_id: number;
  service_name?: string;
  quantity: number;
  unit_price: number | string;
  line_total?: number | string;
}

export interface PaymentRecord {
  payment_id: number;
  invoice_id?: number;
  amount: number | string;
  method: 'online' | 'cash' | 'card';
  status: 'pending' | 'success' | 'failed';
  paid_at?: string | null;
}

export interface Invoice {
  invoice_id: number;
  patient_id: number;
  patient_name?: string;
  appointment_id?: number | null;
  icd10_code?: string | null;
  issue_date: string;
  due_date: string;
  total_amount: number | string;
  amount_paid?: number | string;
  balance?: number | string;
  status: 'unpaid' | 'partial' | 'paid' | 'cancelled';
  /** SB1.10: charge linked to a SNOMED diagnosis; held until its coding is confirmed. */
  diagnosis_id?: number | null;
  billing_hold?: boolean;
  /** 2.14 / 4.4: insurer covering part of the invoice. */
  coverage_id?: number | null;
  coverage?: {
    coverage_id: number;
    payer_name: string;
    member_id: string;
    coverage_percent: string;
    insurer_share: string;
    patient_share: string;
  } | null;
  items?: InvoiceItem[];
  payments?: PaymentRecord[];
}

export interface SystemReport {
  start: string;
  end: string;
  totals: {
    appointments: number;
    logins: number;
  };
  daily: {
    date: string;
    appointments: number;
    logins: number;
  }[];
  appointments_by_status: Record<'booked' | 'completed' | 'cancelled' | 'no_show', number>;
}

export interface PatientReport {
  start: string;
  end: string;
  totals: {
    patients: number;
    visits: number;
  };
  daily: {
    date: string;
    visits: number;
  }[];
  diagnoses: {
    code: string;
    description: string;
    visits: number;
  }[];
}

export interface FinancialReport {
  start: string;
  end: string;
  currency: string;
  totals: {
    revenue: number | string;
    outstanding: number | string;
    open_invoices: number;
  };
  daily: {
    date: string;
    revenue: number | string;
  }[];
}

export interface FhirBundleEntry<T = Record<string, unknown>> {
  fullUrl?: string;
  resource: T;
}

export interface FhirBundle<T = Record<string, unknown>> {
  resourceType: 'Bundle';
  type: string;
  total?: number;
  entry?: FhirBundleEntry<T>[];
}

export interface DevMailMessage {
  id: string;
  kind: 'verify_email' | 'reset_password';
  to: string;
  subject: string;
  html: string;
  text: string;
  sent_at: string;
  delivered_via: string;
}

export interface DicomQcReport {
  status: 'pass' | 'warn' | 'fail';
  checked_instances: number;
  issues: Array<{ level: 'info' | 'warning' | 'error'; code: string; message: string }>;
}

export type Hl7Status =
  'pending' | 'sent' | 'error' | 'retrying' | 'failed' | 'processed' | 'rejected';

export interface Hl7MessageSummary {
  message_id: number;
  direction: 'outbound' | 'inbound';
  message_type: string;
  control_id: string;
  sender: string;
  receiver: string | null;
  status: Hl7Status;
  ack_code: string | null;
  attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
  patient_id: number | null;
  trigger: string | null;
  replay_of: number | null;
  created_at: string | null;
  sent_at: string | null;
}

export interface Hl7Field {
  position: string;
  name: string;
  value: string;
  components: string[];
  repetitions: number;
}

export interface Hl7SegmentNode {
  index: number;
  segment: string;
  description: string;
  fields: Hl7Field[];
}

export interface Hl7Issue {
  level: 'reject' | 'error';
  code: string;
  location: string;
  message: string;
}

export interface Hl7Parsed {
  message_type: string;
  control_id: string;
  version: string;
  segments: Hl7SegmentNode[];
  issues: Hl7Issue[];
}

export interface Hl7MessageDetail extends Hl7MessageSummary {
  raw: string;
  ack_raw: string | null;
  parsed: Hl7Parsed | { error: string };
  ack_parsed: Hl7SegmentNode[] | null;
}

export interface Hl7Stats {
  counts: Record<'outbound' | 'inbound', Partial<Record<Hl7Status, number>>>;
  receiver: string | null;
}
